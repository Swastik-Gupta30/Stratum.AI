import asyncio
from src.database.pg_connection import get_db_connection

async def check_event():
    event_id = 'bed957f4-4c56-48b5-ae96-222564214162'
    async with get_db_connection() as conn:
        status = await conn.fetchrow(
            "SELECT processing_status FROM corporate_action_events WHERE id = $1", 
            event_id
        )
        print("Event Status:", status)
        
        chunks = await conn.fetchval(
            "SELECT count(*) FROM document_chunks WHERE event_id = $1",
            event_id
        )
        print("Chunks in Postgres:", chunks)

if __name__ == "__main__":
    asyncio.run(check_event())
