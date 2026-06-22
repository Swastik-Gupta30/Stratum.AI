"""
Integration tests for the CAACE storage layer.
"""
import pytest
import asyncio
import uuid
import json
from src.database.pg_connection import get_db_connection, health_check as pg_health_check
from src.database.qdrant_index import QdrantManager
from src.database.redis_client import RedisManager
import pytest_asyncio
import src.database.pg_connection as pg_conn

@pytest_asyncio.fixture(autouse=True)
async def reset_pool():
    yield
    if pg_conn._pool:
        await pg_conn._pool.close()
        pg_conn._pool = None

@pytest.mark.asyncio
async def test_postgres_connection():
    """Verify postgresql connection."""
    assert await pg_health_check() is True

@pytest.mark.asyncio
async def test_schema_tables_exist():
    """Verify that all required tables exist."""
    tables = [
        "corporate_action_events",
        "extracted_variables",
        "graph_checkpoints",
        "operational_audit_logs",
        "human_corrections",
        "challenge_mitigations"
    ]
    
    async with get_db_connection() as conn:
        for table in tables:
            result = await conn.fetchval(
                "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_schema = 'public' AND table_name = $1)",
                table
            )
            assert result is True, f"Table {table} does not exist"

@pytest.mark.asyncio
async def test_qdrant_collections_exist():
    """Verify that Qdrant collections were created successfully."""
    q_mgr = QdrantManager()
    collections = await q_mgr.client.get_collections()
    collection_names = [col.name for col in collections.collections]
    
    assert "document_chunks" in collection_names
    assert "regulatory_knowledge" in collection_names
    assert "corrections" in collection_names

@pytest.mark.asyncio
async def test_redis_lock():
    """Verify Redis distributed lock avoids duplicate acquisition."""
    r_mgr = RedisManager()
    
    lock_key = "test_lock_123"
    
    async with r_mgr.get_lock(lock_key, timeout=5) as lock1:
        assert lock1 is not None, "First lock should be acquired"
        
        # Try to acquire the same lock
        async with r_mgr.get_lock(lock_key, timeout=1) as lock2:
            assert lock2 is None, "Second lock should be blocked"

@pytest.mark.asyncio
async def test_insert_corporate_event():
    """Verify inserting and reading a row from corporate_action_events."""
    async with get_db_connection() as conn:
        test_exchange_id = f"TEST_BSE_{uuid.uuid4()}"
        
        await conn.execute(
            """
            INSERT INTO corporate_action_events (exchange_broadcast_id, isin, ticker, company_name, event_type, raw_document_url)
            VALUES ($1, 'INE123456789', 'TESTTICKER', 'Test Company Ltd.', 'BUYBACK', 'http://example.com')
            """,
            test_exchange_id
        )
        
        row = await conn.fetchrow(
            "SELECT ticker, event_type FROM corporate_action_events WHERE exchange_broadcast_id = $1",
            test_exchange_id
        )
        
        assert row["ticker"] == "TESTTICKER"
        assert row["event_type"] == "BUYBACK"
        
        # Cleanup
        await conn.execute("DELETE FROM corporate_action_events WHERE exchange_broadcast_id = $1", test_exchange_id)

@pytest.mark.asyncio
async def test_insert_extracted_variable():
    """Verify inserting and reading a linked row in extracted_variables."""
    async with get_db_connection() as conn:
        test_exchange_id = f"TEST_BSE_{uuid.uuid4()}"
        
        # Insert parent
        event_id = await conn.fetchval(
            """
            INSERT INTO corporate_action_events (exchange_broadcast_id, isin, ticker, company_name, event_type, raw_document_url)
            VALUES ($1, 'INE123456789', 'TESTTICKER', 'Test Company Ltd.', 'BUYBACK', 'http://example.com')
            RETURNING id
            """,
            test_exchange_id
        )
        
        # Insert child
        await conn.execute(
            """
            INSERT INTO extracted_variables (event_id, variable_key, extracted_value_json, citation_source_text, char_offset_start, char_offset_end, extraction_confidence)
            VALUES ($1, 'buyback_price', $2::jsonb, 'Citation text', 0, 10, 0.99)
            """,
            event_id,
            json.dumps({"value": 100})
        )
        
        row = await conn.fetchrow("SELECT variable_key FROM extracted_variables WHERE event_id = $1", event_id)
        assert row["variable_key"] == "buyback_price"
        
        # Cleanup
        await conn.execute("DELETE FROM corporate_action_events WHERE id = $1", event_id)

@pytest.mark.asyncio
async def test_qdrant_upsert_and_search():
    """Verify Qdrant vector insertion and retrieval."""
    q_mgr = QdrantManager()
    
    point_id = str(uuid.uuid4())
    tenant_id = "tenant_xyz"
    vector = [0.1] * 1536  # Size 1536
    payload = {
        "tenant_id": tenant_id,
        "event_id": str(uuid.uuid4()),
        "document_type": "TEST_DOC",
        "item_section": "TEST_SECTION",
        "contains_tables": False
    }
    
    # Upsert
    await q_mgr.upsert_chunks("document_chunks", [{"id": point_id, "vector": vector, "payload": payload}])
    
    # Search
    results = await q_mgr.search("document_chunks", query_vector=vector, filters={"tenant_id": tenant_id}, limit=5)
    
    found = any(r["id"] == point_id for r in results)
    assert found is True, "Inserted point should be found"
    
    # Cleanup
    await q_mgr.client.delete(collection_name="document_chunks", points_selector=[point_id])
