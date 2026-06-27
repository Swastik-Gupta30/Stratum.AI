import asyncio
from psycopg_pool import AsyncConnectionPool

pool = AsyncConnectionPool("postgresql://postgres:postgres@localhost:5432/postgres", check=False)
print("Created pool at module level successfully!")

async def test():
    async with pool.connection() as conn:
        print("Connected!")
        
# asyncio.run(test())
