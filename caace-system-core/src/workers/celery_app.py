import os
from celery import Celery
from src.config import settings

# Initialize Celery app
celery_app = Celery(
    "caace_workers",
    broker=settings.RABBITMQ_URL,
    backend=settings.REDIS_URL,
    include=["src.workers.ingest_task", "src.workers.resume_task"]
)

# Optional configuration, see the application user guide.
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],  # Ignore other content
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
)
