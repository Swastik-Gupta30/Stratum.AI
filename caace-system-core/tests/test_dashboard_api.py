import pytest
from httpx import AsyncClient, ASGITransport
from src.api.main import app

@pytest.mark.asyncio
async def test_get_events_returns_200():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/events/")
    assert response.status_code == 200
    data = response.json()
    assert "events" in data
    assert "total" in data

@pytest.mark.asyncio
async def test_get_events_with_status_filter():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/events/?status_filter=COMPLETED")
    assert response.status_code == 200
    data = response.json()
    for event in data["events"]:
        assert event["processing_status"] == "COMPLETED"

@pytest.mark.asyncio
async def test_get_event_review_not_found():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/events/00000000-0000-0000-0000-000000000000/review")
    assert response.status_code == 404

@pytest.mark.asyncio
async def test_approve_invalid_action():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/api/v1/events/fake-id/approve", json={
            "action": "INVALID",
            "analyst_id": "test"
        })
    assert response.status_code == 422

@pytest.mark.asyncio
async def test_approve_event_not_found():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/api/v1/events/00000000-0000-0000-0000-000000000000/approve", json={
            "action": "APPROVE",
            "analyst_id": "test",
            "commentary": ""
        })
    assert response.status_code == 404

@pytest.mark.asyncio
async def test_approve_wrong_status():
    import uuid
    from src.database.pg_connection import get_db_connection
    event_id = str(uuid.uuid4())
    async with get_db_connection() as conn:
        await conn.execute(
            """
            INSERT INTO corporate_action_events 
            (id, exchange_broadcast_id, isin, ticker, company_name, event_type, processing_status, raw_document_url)
            VALUES ($1, $2, 'US123', 'TEST', 'Test Co', 'BUYBACK', 'INGESTED', 'url')
            """,
            event_id, str(uuid.uuid4())
        )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.post(f"/api/v1/events/{event_id}/approve", json={
                "action": "APPROVE",
                "analyst_id": "test"
            })
        assert response.status_code == 400
        assert "not awaiting human review" in response.json()["detail"]
    finally:
        async with get_db_connection() as conn:
            await conn.execute("DELETE FROM corporate_action_events WHERE id = $1", event_id)

@pytest.mark.asyncio
async def test_websocket_connects_and_receives_status():
    from fastapi.testclient import TestClient
    import uuid
    from src.database.pg_connection import get_db_connection
    event_id = str(uuid.uuid4())
    
    # insert event
    async with get_db_connection() as conn:
        await conn.execute(
            """
            INSERT INTO corporate_action_events 
            (id, exchange_broadcast_id, isin, ticker, company_name, event_type, processing_status, raw_document_url)
            VALUES ($1, $2, 'US123', 'TEST', 'Test Co', 'BUYBACK', 'PROCESSING', 'url')
            """,
            event_id, str(uuid.uuid4())
        )
        
    try:
        client = TestClient(app)
        with client.websocket_connect(f"/ws/events/{event_id}") as websocket:
            data = websocket.receive_json()
            assert "status" in data
            assert data["status"] == "PROCESSING"
    finally:
        async with get_db_connection() as conn:
            await conn.execute("DELETE FROM corporate_action_events WHERE id = $1", event_id)

@pytest.mark.asyncio
async def test_config_event_types():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/config/event-types")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["event_types"], list)
    assert len(data["event_types"]) > 0
    assert isinstance(data["processing_statuses"], list)
    assert len(data["processing_statuses"]) > 0

