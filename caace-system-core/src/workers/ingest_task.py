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
        from src.graph.workflow_graph import graph
        config = {"configurable": {"thread_id": event_id}}
        initial_state = {"event_id": event_id}
        
        # Update Event Status to PROCESSING before we start graph
        async with get_db_connection() as conn:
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
        await graph.ainvoke(initial_state, config=config)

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
