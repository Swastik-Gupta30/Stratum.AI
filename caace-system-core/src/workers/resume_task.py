import asyncio
import os
import json
import logging
from celery import shared_task
from src.database.pg_connection import get_db_connection

logger = logging.getLogger(__name__)

async def resume_graph_async(event_id: str):
    logger.info(f"Resuming graph for event: {event_id}")
    config = {"configurable": {"thread_id": event_id}}
    
    from src.graph.workflow_graph import get_compiled_graph
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg_pool import AsyncConnectionPool
    
    db_url = os.getenv("DATABASE_URL", "postgresql://caace_user:caace_password@postgres:5432/caace_db")
    async with AsyncConnectionPool(db_url, check=False) as a_pool:
        memory = AsyncPostgresSaver(a_pool)
        graph = get_compiled_graph(memory)
        
        # Passing None resumes from the updated state
        await graph.ainvoke(None, config=config)
        
        # Wait to see if graph finished or paused again
        state_snapshot = await graph.aget_state(config)
        if state_snapshot and state_snapshot.next:
            if "human_review" in state_snapshot.next:
                logger.info(f"Graph paused AGAIN for human review: {event_id}")
                async with get_db_connection() as conn:
                    await conn.execute(
                        "UPDATE corporate_action_events SET processing_status = 'HUMAN_REVIEW' WHERE id = $1",
                        event_id
                    )
        else:
            logger.info(f"Graph completed entirely for {event_id}")
            
            final_status = "COMPLETED"
            if state_snapshot and state_snapshot.values.get("critical_error"):
                final_status = "FAILED"
                
            async with get_db_connection() as conn:
                await conn.execute(
                    "UPDATE corporate_action_events SET processing_status = $1 WHERE id = $2",
                    final_status, event_id
                )
                
                # If completed successfully, dump the final variables to the relational table
                if final_status == "COMPLETED" and state_snapshot and "extracted_variables" in state_snapshot.values:
                    await conn.execute("DELETE FROM extracted_variables WHERE event_id = $1", event_id)
                    ext_vars = state_snapshot.values["extracted_variables"]
                    for k, v in ext_vars.items():
                        # Handle potential missing keys gracefully
                        val = v.get("extracted_value")
                        if val is None:
                            val = {}
                        await conn.execute("""
                            INSERT INTO extracted_variables 
                            (event_id, variable_key, extracted_value_json, citation_source_text, char_offset_start, char_offset_end, extraction_confidence, verified_by_human)
                            VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7, $8)
                        """, event_id, k, json.dumps(val), 
                        v.get("citation_source_text", ""), 
                        v.get("char_offset_start", 0), 
                        v.get("char_offset_end", 0), 
                        float(v.get("extraction_confidence", 0.0)), 
                        bool(v.get("verified_by_human", False)))

@shared_task(bind=True, max_retries=3)
def resume_graph(self, event_id: str):
    """
    Celery task wrapper to resume the graph.
    """
    return asyncio.run(resume_graph_async(event_id))
