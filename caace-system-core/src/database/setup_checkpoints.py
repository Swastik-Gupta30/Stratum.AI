import os
from psycopg_pool import ConnectionPool
from langgraph.checkpoint.postgres import PostgresSaver

def main():
    db_url = os.getenv('DATABASE_URL', 'postgresql://caace_user:caace_password@postgres:5432/caace_db')
    print(f"Setting up checkpointer tables on {db_url}")
    # CREATE INDEX CONCURRENTLY must be run outside a transaction block (autocommit=True)
    pool = ConnectionPool(db_url, kwargs={'autocommit': True})
    memory = PostgresSaver(pool)
    memory.setup()
    print("Checkpointer tables setup complete.")

if __name__ == "__main__":
    main()
