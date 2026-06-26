import os
import shutil
import uuid
from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks, Form
from pydantic import BaseModel
from celery.result import AsyncResult
from src.database.pg_connection import get_db_connection

router = APIRouter(prefix="/api/v1/ingest", tags=["Ingestion"])

class IngestionStatusResponse(BaseModel):
    task_id: str
    status: str
    result: dict | None = None

@router.post("/disclosure")
async def ingest_disclosure(
    exchange_broadcast_id: str = Form(...),
    isin: str = Form(...),
    ticker: str = Form(...),
    company_name: str = Form(...),
    event_type: str = Form(...),
    file: UploadFile = File(...)
):
    """
    Endpoint to ingest a new disclosure PDF file.
    Creates an event row in DB and triggers Celery task.
    """
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    
    # Save file locally
    upload_dir = os.getenv("UPLOAD_DIR", "/tmp/uploads")
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, f"{uuid.uuid4()}_{file.filename}")
    
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {e}")

    # Safely truncate isin to 12 chars to avoid DB errors
    safe_isin = isin.strip()[:12] if isin else ""

    # Insert into database
    async with get_db_connection() as conn:
        # Generate a unique exchange broadcast ID to avoid duplicate key errors
        unique_exchange_id = str(uuid.uuid4())
        try:
            event_id = await conn.fetchval(
                """
                INSERT INTO corporate_action_events 
                (exchange_broadcast_id, isin, ticker, company_name, event_type, raw_document_url)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING id
                """,
                unique_exchange_id, safe_isin, ticker, company_name, event_type, file_path
            )
        except Exception as e:
            # Usually unique constraint violation – return a clear error
            raise HTTPException(status_code=400, detail=f"Database error: {e}")

    # Dispatch Celery task
    # We must import inside or at the top
    from src.workers.ingest_task import process_filing
    task = process_filing.delay(str(event_id), file_path, "disclosure")

    return {"message": "Ingestion started", "task_id": task.id, "event_id": str(event_id)}

@router.get("/status/{task_id}", response_model=IngestionStatusResponse)
async def get_ingestion_status(task_id: str):
    """
    Check the status of a celery task.
    """
    from src.workers.celery_app import celery_app
    task = celery_app.AsyncResult(task_id)
    response = {
        "task_id": task_id,
        "status": task.status,
    }
    if task.ready():
        if task.successful():
            response["result"] = task.result
        else:
            response["result"] = {"error": str(task.result)}
    return response
