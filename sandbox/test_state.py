import asyncio
import json
import psycopg

async def main():
    conn_string = "postgresql://caace_user:caace_password@localhost:5432/caace_db"
    
    try:
        # We use psycopg 3
        async with await psycopg.AsyncConnection.connect(conn_string) as conn:
            # Check if there are checkpoints for this event_id
            event_id = "c09de9bf-37a5-4236-b5fa-45f18407faf2"
            
            print(f"Querying checkpoints for thread_id = {event_id}...")
            async with conn.cursor() as cur:
                await cur.execute("SELECT thread_id, checkpoint_id, checkpoint FROM checkpoints WHERE thread_id = %s", (event_id,))
                rows = await cur.fetchall()
                
                print(f"Found {len(rows)} checkpoints.")
                if not rows:
                    print("NO CHECKPOINTS FOUND FOR THIS EVENT ID!")
                else:
                    print("Checkpoints exist in DB. The dashboard should be able to read them.")
                    # print the last checkpoint keys
                    last_cp = rows[-1][2]
                    
    except Exception as e:
        print(f"Error connecting or querying: {e}")

if __name__ == "__main__":
    asyncio.run(main())
