import json
from typing import Literal, Any, Dict, List
from datetime import datetime
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException, Query
from pydantic import BaseModel
import asyncio

from src.database.pg_connection import get_db_connection

router = APIRouter(prefix="/api/v1", tags=["Dashboard"])

# ─────────────────────────────────────────────────────────
# WEBSOCKET MANAGER
# ─────────────────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active: dict[str, list[WebSocket]] = {}

    async def connect(self, event_id: str, ws: WebSocket):
        await ws.accept()
        self.active.setdefault(event_id, []).append(ws)

    def disconnect(self, event_id: str, ws: WebSocket):
        conns = self.active.get(event_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, event_id: str, message: dict):
        for ws in self.active.get(event_id, []):
            try:
                await ws.send_json(message)
            except Exception:
                pass

manager = ConnectionManager()

# ─────────────────────────────────────────────────────────
# ENDPOINTS
# ─────────────────────────────────────────────────────────

@router.get("/events/")
async def get_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = None
):
    offset = (page - 1) * page_size
    async with get_db_connection() as conn:
        events = await conn.fetch(
            """
            SELECT id AS event_id, exchange_broadcast_id, isin, ticker,
                   company_name, event_type, processing_status,
                   raw_document_url, created_at, updated_at
            FROM corporate_action_events
            WHERE ($1::text IS NULL OR processing_status = $1)
            ORDER BY updated_at DESC
            LIMIT $2 OFFSET $3
            """,
            status_filter, page_size, offset
        )
        total = await conn.fetchval(
            """
            SELECT COUNT(*) FROM corporate_action_events
            WHERE ($1::text IS NULL OR processing_status = $1)
            """,
            status_filter
        )
    return {
        "events": [dict(e) for e in events],
        "total": total,
        "page": page,
        "page_size": page_size
    }

@router.get("/events/{event_id}/review")
async def get_event_review(event_id: str):
    async with get_db_connection() as conn:
        # Step 1: Fetch metadata
        metadata = await conn.fetchrow(
            "SELECT * FROM corporate_action_events WHERE id = $1",
            event_id
        )
        if not metadata:
            raise HTTPException(status_code=404, detail="Event not found")
        
        # Step 2: Fetch extracted variables
        extracted = await conn.fetch(
            """
            SELECT variable_key, extracted_value_json,
                   citation_source_text, char_offset_start,
                   char_offset_end, extraction_confidence,
                   verified_by_human
            FROM extracted_variables
            WHERE event_id = $1
            ORDER BY created_at ASC
            """,
            event_id
        )
        
        # Step 3: Load LangGraph checkpoint state
        math_results = {}
        compliance_flags = []
        extracted_variables_state = {}
        synthesis_output = {}
        try:
            import os
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg_pool import AsyncConnectionPool
            
            db_url = os.getenv("DATABASE_URL", "postgresql://caace_user:caace_password@postgres:5432/caace_db")
            async with AsyncConnectionPool(db_url, check=False) as a_pool:
                memory = AsyncPostgresSaver(a_pool)
                state_snapshot = await memory.aget({"configurable": {"thread_id": event_id}})
                if state_snapshot and state_snapshot.get("channel_values"):
                    math_results = state_snapshot["channel_values"].get("math_results", {})
                    compliance_flags = state_snapshot["channel_values"].get("compliance_flags", [])
                    extracted_variables_state = state_snapshot["channel_values"].get("extracted_variables", {})
                    synthesis_output = state_snapshot["channel_values"].get("synthesis_output", {})
                    raw_markdown = state_snapshot["channel_values"].get("raw_markdown", "")
        except Exception as e:
            import logging
            logging.error(f"Failed to fetch LangGraph state for {event_id}: {e}")
            # fallback if checkpointer fails
            raw_markdown = ""

        # Step 4: Fetch correction history
        corrections = await conn.fetch(
            """
            SELECT variable_key, original_value, corrected_value,
                   correction_reason, corrected_by, created_at
            FROM human_corrections
            WHERE event_id = $1
            ORDER BY created_at DESC
            """,
            event_id
        )
        
        # Step 5: Fetch audit summary
        audit_summary = await conn.fetchrow(
            """
            SELECT
              SUM(tokens_consumed_input + tokens_consumed_output) AS total_tokens,
              SUM(execution_cost) AS total_cost_usd,
              SUM(node_execution_latency_ms) AS total_latency_ms
            FROM operational_audit_logs
            WHERE event_id = $1
            """,
            event_id
        )

    # Convert asyncpg Records to dict
    metadata_dict = dict(metadata)
    
    # Merge DB overrides with LangGraph state variables
    # The LangGraph state is the primary source of truth for extracted vars
    extracted_list = []
    
    # If the checkpointer has variables, prefer them
    for var_key, var_data in extracted_variables_state.items():
        if isinstance(var_data, dict):
            d = var_data.copy()
            # Rename extraction_status -> verified_by_human for UI
            d["verified_by_human"] = d.get("verified_by_human", d.get("extraction_status") == "HUMAN_VERIFIED")
            extracted_list.append(d)
        
    return {
        "event_id": event_id,
        "metadata": metadata_dict,
        "extracted_variables": extracted_list,
        "math_results": math_results,
        "compliance_flags": compliance_flags,
        "synthesis_output": synthesis_output,
        "raw_markdown": raw_markdown,
        "correction_history": [dict(c) for c in corrections],
        "audit_summary": dict(audit_summary) if audit_summary else {}
    }


class ApprovalRequest(BaseModel):
    action: Literal["APPROVE", "REJECT", "OVERRIDE"]
    override_variables: dict[str, Any] = {}
    commentary: str = ""
    analyst_id: str

@router.post("/events/{event_id}/approve")
async def approve_event(event_id: str, payload: ApprovalRequest):
    async with get_db_connection() as conn:
        # Step 1: Verify event exists and is in HUMAN_REVIEW
        status = await conn.fetchval(
            "SELECT processing_status FROM corporate_action_events WHERE id = $1",
            event_id
        )
        if not status:
            raise HTTPException(status_code=404, detail="Event not found")
        if status != "HUMAN_REVIEW":
            raise HTTPException(
                status_code=400, 
                detail=f"Event is not awaiting human review. Current status: {status}"
            )
            
        # Step 2: Load current checkpoint state
        config = {"configurable": {"thread_id": event_id}}
        
        import os
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg_pool import AsyncConnectionPool
        from src.graph.workflow_graph import get_compiled_graph
        
        db_url = os.getenv("DATABASE_URL", "postgresql://caace_user:caace_password@postgres:5432/caace_db")
        
        async with AsyncConnectionPool(db_url, check=False) as a_pool:
            memory = AsyncPostgresSaver(a_pool)
            graph = get_compiled_graph(memory)
            state_snapshot = await graph.aget_state(config)
            if not state_snapshot or not state_snapshot.values:
                raise HTTPException(status_code=500, detail="Could not retrieve graph state for event.")
            
            current_state = dict(state_snapshot.values)
            ext_vars = current_state.get("extracted_variables", {})
            
            # Step 3: Handle Overrides
            if payload.override_variables:
                for key, new_val in payload.override_variables.items():
                    # Read original from state instead of DB (which might be empty)
                    orig_json = "{}"
                    if key in ext_vars and "extracted_value" in ext_vars[key]:
                        orig_json = json.dumps(ext_vars[key]["extracted_value"])
                    
                    new_json = json.dumps(new_val)
                    
                    await conn.execute(
                        """
                        INSERT INTO human_corrections 
                        (event_id, variable_key, original_value, corrected_value, correction_reason, corrected_by)
                        VALUES ($1, $2, $3::jsonb, $4::jsonb, $5, $6)
                        """,
                        event_id, key, orig_json, new_json, payload.commentary, payload.analyst_id
                    )
                    
                    # We no longer need to update extracted_variables DB table here,
                    # because it is populated on completion. We just update the state.
            
            # Step 4: Mutate state
            
            if payload.action == "APPROVE":
                current_state["human_review_notes"] = payload.commentary
                current_state["routing_destination"] = "synthesis"
                current_state["critical_error"] = False
            elif payload.action == "REJECT":
                current_state["human_review_notes"] = payload.commentary
                current_state["routing_destination"] = "error_handler"
                current_state["critical_error"] = True
            elif payload.action == "OVERRIDE":
                current_state["human_review_notes"] = payload.commentary
                current_state["routing_destination"] = "extractor"
                current_state["critical_error"] = False
                current_state["iteration_count"] = 0
                
                ext_vars = current_state.get("extracted_variables", {})
                corr_hist = current_state.get("correction_history", [])
                for k, new_val in payload.override_variables.items():
                    orig_val = None
                    if k in ext_vars:
                        orig_val = ext_vars[k].get("extracted_value")
                    
                    ext_vars[k] = {
                        "extracted_value": new_val,
                        "extraction_status": "HUMAN_VERIFIED",
                        "extraction_confidence": 1.0,
                        "citation_source_text": ext_vars[k].get("citation_source_text", ""),
                        "char_offset_start": ext_vars[k].get("char_offset_start", 0),
                        "char_offset_end": ext_vars[k].get("char_offset_end", 0),
                        "verified_by_human": True
                    }
                    
                    corr_hist.append({
                        "variable_key": k,
                        "original_value": orig_val,
                        "corrected_value": new_val,
                        "correction_reason": payload.commentary,
                        "corrected_by": payload.analyst_id,
                        "created_at": datetime.utcnow().isoformat()
                    })
                    
                current_state["extracted_variables"] = ext_vars
                current_state["correction_history"] = corr_hist
    
            # Update state in graph checkpointer
            await graph.aupdate_state(config, current_state)
    
            # Step 5: RESUME THE GRAPH
            # Since we updated the state manually, we trigger the celery worker to resume!
            # We don't use graph.ainvoke here because dashboard runs in backend. We trigger Celery!
            from src.workers.celery_app import celery_app
            celery_app.send_task(
                "src.workers.resume_task.resume_graph",
                args=[event_id]
            )
        
        # Step 6: Update processing_status in DB
        new_status = "PROCESSING" if payload.action in ["APPROVE", "OVERRIDE"] else "FAILED"
        await conn.execute(
            "UPDATE corporate_action_events SET processing_status = $1, updated_at = NOW() WHERE id = $2",
            new_status, event_id
        )
        
    # Step 7: Broadcast WebSocket update
    await manager.broadcast(event_id, {
        "event_id": event_id,
        "status": new_status,
        "action_taken": payload.action,
        "analyst_id": payload.analyst_id,
        "timestamp": datetime.utcnow().isoformat(),
        "message": f"Action {payload.action} by {payload.analyst_id}"
    })
    
    return {
        "event_id": event_id,
        "status": new_status,
        "action_taken": payload.action,
        "routing_destination": current_state["routing_destination"],
        "graph_resumed": True
    }


@router.get("/events/{event_id}/status")
async def get_event_status(event_id: str):
    async with get_db_connection() as conn:
        row = await conn.fetchrow(
            "SELECT processing_status, updated_at FROM corporate_action_events WHERE id = $1",
            event_id
        )
        if not row:
            raise HTTPException(status_code=404, detail="Event not found")
            
    return {
        "event_id": event_id,
        "processing_status": row["processing_status"],
        "last_updated": row["updated_at"].isoformat() if row["updated_at"] else None
    }


@router.websocket("/ws/events/{event_id}")
async def websocket_endpoint(ws: WebSocket, event_id: str):
    await manager.connect(event_id, ws)
    try:
        async with get_db_connection() as conn:
            row = await conn.fetchrow(
                "SELECT processing_status, updated_at FROM corporate_action_events WHERE id = $1",
                event_id
            )
            if row:
                await ws.send_json({
                    "event_id": event_id,
                    "status": row["processing_status"],
                    "timestamp": row["updated_at"].isoformat() if row["updated_at"] else None,
                    "message": "Connected"
                })
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(event_id, ws)


@router.get("/config/event-types")
async def get_config_event_types():
    # Always return a full list of event types for the UI dropdown
    event_types = ["BUYBACK", "DEMERGER", "OPEN_OFFER", "RIGHTS_ISSUE", "MERGER_SCHEME"]
        
    return {
        "event_types": event_types,
        "processing_statuses": ["INGESTED", "PROCESSING", "HUMAN_REVIEW", "COMPLETED", "FAILED"]
    }
