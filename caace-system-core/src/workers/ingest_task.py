import os
import asyncio
import uuid
import time
import logging
from typing import Dict, Any

from celery import shared_task
from pydantic import ValidationError

from src.ingestion.pdf_parser import parse_to_markdown
from src.ingestion.chunker import chunk_markdown
from src.ingestion.offset_mapper import generate_offset_mapping
from src.ingestion.embedder import embed_chunks
from src.database.pg_connection import get_db_connection
from src.database.qdrant_index import QdrantManager

logger = logging.getLogger(__name__)

async def process_filing_async(event_id: str, pdf_path: str, document_type: str = "disclosure"):
    """
    Async logic for processing the filing.
    """
    start_time = time.time()
    try:
        # Step 1: Parse to Markdown
        logger.info(f"Parsing PDF to Markdown: {pdf_path}")
        markdown_text = parse_to_markdown(pdf_path)
        if not markdown_text:
            raise ValueError("Failed to parse PDF or returned empty text.")

        # Step 2: Chunk Markdown
        logger.info("Chunking Markdown...")
        chunks = chunk_markdown(markdown_text)

        # Step 3: Offset Mapping
        logger.info("Generating Offset Maps...")
        with open(pdf_path, 'rb') as f:
            # We need raw text for basic pdf offset map approximation.
            # Usually we'd extract raw text here to align.
            import pdfplumber
            with pdfplumber.open(f) as pdf:
                raw_pdf_text = "".join([p.extract_text() or "" for p in pdf.pages])
                
        offset_maps = generate_offset_mapping(raw_pdf_text, markdown_text, chunks)

        # Step 4: Embed chunks
        logger.info("Embedding chunks...")
        chunk_texts = [c.text for c in chunks]
        embeddings = embed_chunks(chunk_texts)

        # Step 5: Store in Postgres and Qdrant
        logger.info("Storing metadata and chunks...")
        qdrant = QdrantManager()
        
        qdrant_points = []
        async with get_db_connection() as conn:
            for i, chunk in enumerate(chunks):
                # Insert into Postgres document_chunks
                chunk_id = await conn.fetchval(
                    """
                    INSERT INTO document_chunks (event_id, chunk_index, text_content, token_count, char_offset_start, char_offset_end)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    RETURNING id
                    """,
                    event_id, i, chunk.text, chunk.token_count, chunk.char_start, chunk.char_end
                )
                
                # Insert offset mapping
                omap = offset_maps[i]
                await conn.execute(
                    """
                    INSERT INTO offset_mappings (chunk_id, markdown_char_start, markdown_char_end, pdf_char_start, pdf_char_end)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    chunk_id, omap.markdown_char_start, omap.markdown_char_end, omap.pdf_char_start, omap.pdf_char_end
                )
                
                # Prepare Qdrant point
                qdrant_points.append({
                    "id": chunk_id,
                    "vector": embeddings[i],
                    "payload": {
                        "event_id": event_id,
                        "document_type": document_type,
                        "chunk_index": i,
                        "tenant_id": "default_tenant",
                        "chunk_text": chunk.text,
                        "char_offset_start": chunk.char_start,
                        "char_offset_end": chunk.char_end
                    }
                })
        
        # Upsert into Qdrant
        await qdrant.upsert_chunks("document_chunks", qdrant_points)

        # Trigger graph
        from src.graph.workflow_graph import get_compiled_graph
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg_pool import AsyncConnectionPool
        
        config = {"configurable": {"thread_id": event_id}}
        
        async with get_db_connection() as conn:
            # Fetch event_type and ticker
            row = await conn.fetchrow(
                "SELECT event_type, ticker FROM corporate_action_events WHERE id = $1",
                event_id
            )
            
            initial_state = {
                "event_id": event_id,
                "event_type": row["event_type"] if row else "UNKNOWN",
                "ticker": row["ticker"] if row else "UNKNOWN",
                "routing_destination": "extractor"
            }
            
            # Update Event Status to PROCESSING before we start graph
            await conn.execute(
                "UPDATE corporate_action_events SET processing_status = 'PROCESSING' WHERE id = $1",
                event_id
            )
            # Log audit
            elapsed_ms = int((time.time() - start_time) * 1000)
            await conn.execute(
                """
                INSERT INTO operational_audit_logs (event_id, node_name, agent_type, node_execution_latency_ms)
                VALUES ($1, 'ingestion_task', 'ingestion_worker', $2)
                """,
                event_id, elapsed_ms
            )

        # We must kick off the graph. ainvoke will run it asynchronously, but since we are in a celery worker 
        # that uses asyncio.run, we can await it here. This will block the worker until human review is needed.
        logger.info(f"Triggering LangGraph for event {event_id}")
        
        db_url = os.getenv("DATABASE_URL", "postgresql://caace_user:caace_password@postgres:5432/caace_db")
        async with AsyncConnectionPool(db_url, check=False) as a_pool:
            memory = AsyncPostgresSaver(a_pool)
            graph = get_compiled_graph(memory)
            await graph.ainvoke(initial_state, config=config)
            
            # Check if the graph paused at human_review
            state_snapshot = await graph.aget_state(config)
            if state_snapshot and state_snapshot.next:
                if "human_review" in state_snapshot.next:
                    logger.info(f"Graph paused for human review: {event_id}")
                    async with get_db_connection() as conn:
                        await conn.execute(
                            "UPDATE corporate_action_events SET processing_status = 'HUMAN_REVIEW' WHERE id = $1",
                            event_id
                        )
            else:
                # If no next node, it means it completed entirely
                logger.info(f"Graph completed entirely for {event_id}")
                
                final_status = "COMPLETED"
                if state_snapshot and state_snapshot.values.get("critical_error"):
                    final_status = "FAILED"
                    
                async with get_db_connection() as conn:
                    await conn.execute(
                        "UPDATE corporate_action_events SET processing_status = $1 WHERE id = $2",
                        final_status, event_id
                    )

        logger.info(f"Successfully processed filing: {event_id}")
        return {"status": "success", "chunks_processed": len(chunks)}

    except Exception as e:
        logger.error(f"Error processing filing {event_id}: {e}")
        # Log error in DB
        async with get_db_connection() as conn:
            await conn.execute(
                "UPDATE corporate_action_events SET processing_status = 'FAILED' WHERE id = $1",
                event_id
            )
        raise e

@shared_task(bind=True, max_retries=3)
def process_filing(self, event_id: str, pdf_path: str, document_type: str = "disclosure"):
    """
    Celery task wrapper to process the filing.
    """
    return asyncio.run(process_filing_async(event_id, pdf_path, document_type))
