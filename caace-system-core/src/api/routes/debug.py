import logging
from fastapi import APIRouter, HTTPException
from src.database.pg_connection import get_db_connection

router = APIRouter(prefix="/api/v1/debug", tags=["Debug"])
logger = logging.getLogger(__name__)

@router.get("/event/{event_id}")
async def get_event_debug_info(event_id: str):
    """
    Visual debugging endpoint to see exactly what happened during ingestion.
    Returns the event metadata, all chunks with full text, and audit logs.
    """
    async with get_db_connection() as conn:
        # 1. Get Event metadata
        event = await conn.fetchrow(
            "SELECT id, company_name, event_type, processing_status, created_at FROM corporate_action_events WHERE id = $1",
            event_id
        )
        if not event:
            raise HTTPException(status_code=404, detail="Event not found")
        
        # 2. Get Chunks (ordered by index)
        chunks = await conn.fetch(
            "SELECT chunk_index, token_count, char_offset_start, char_offset_end, text_content FROM document_chunks WHERE event_id = $1 ORDER BY chunk_index",
            event_id
        )
        
        # 3. Get Audit Log
        audit_log = await conn.fetchrow(
            "SELECT node_name, agent_type, node_execution_latency_ms, created_at FROM operational_audit_logs WHERE event_id = $1",
            event_id
        )

    return {
        "event": dict(event),
        "chunks_count": len(chunks),
        "audit_log": dict(audit_log) if audit_log else None,
        "chunks": [dict(c) for c in chunks]
    }
