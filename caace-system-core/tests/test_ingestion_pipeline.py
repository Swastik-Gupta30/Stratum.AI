import os
import pytest
import asyncio
from src.database.pg_connection import get_db_connection
from src.database.qdrant_index import QdrantManager
from src.ingestion.pdf_parser import parse_to_markdown

@pytest.mark.asyncio
async def test_pdf_parsing():
    """Test that PDF parsing works for the smoke test document."""
    pdf_path = os.path.join(os.path.dirname(__file__), "..", "test_fixtures", "docuu.pdf")
    if not os.path.exists(pdf_path):
        pytest.skip(f"Test fixture {pdf_path} not found.")
        
    markdown = parse_to_markdown(pdf_path)
    assert markdown is not None
    assert len(markdown) > 0

@pytest.mark.asyncio
async def test_ingestion_pipeline_db_inserts():
    """
    Test that chunks and offset mappings are correctly stored in DB.
    Requires running the celery task or mocking it.
    """
    # This is a placeholder for a full end-to-end test 
    # which would require the FastAPI app and Celery worker running.
    # In a real environment, we'd use TestClient to post to /disclosure
    # and poll the status endpoint until success, then check DB.
    pass
