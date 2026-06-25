import asyncio
import os
from src.database.qdrant_index import QdrantManager
from qdrant_client.http import models

async def check():
    q = QdrantManager()
    r = await q.client.scroll(
        collection_name='document_chunks', 
        scroll_filter=models.Filter(
            must=[models.FieldCondition(key='event_id', match=models.MatchValue(value='2a8376ac-7d26-4233-b0cc-1535d2946fd6'))]
        ), 
        limit=2
    )
    print('Points found:', len(r[0]))
    for p in r[0]:
        print(p.payload)

if __name__ == "__main__":
    asyncio.run(check())
