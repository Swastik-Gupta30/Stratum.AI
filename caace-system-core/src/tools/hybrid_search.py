import os
import logging
from collections import defaultdict

import cohere
from fastembed import TextEmbedding
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)


class HybridSearchTool:
    def __init__(self):
        qdrant_url = os.getenv("QDRANT_URL", "http://localhost:6333")
        self.qdrant_client = AsyncQdrantClient(url=qdrant_url)

        self.embedding_model = TextEmbedding("BAAI/bge-small-en-v1.5")

        cohere_api_key = os.getenv("COHERE_API_KEY")
        if cohere_api_key:
            self.cohere_client = cohere.AsyncClient(cohere_api_key)
        else:
            self.cohere_client = None

    async def search(
        self,
        queries: list[str],
        event_id: str,
        tenant_id: str,
        top_k: int = 25,
    ) -> list[dict]:

        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="event_id",
                    match=models.MatchValue(value=event_id),
                ),
                models.FieldCondition(
                    key="tenant_id",
                    match=models.MatchValue(value=tenant_id),
                ),
            ]
        )

        # 1. Dense Search
        embeddings = list(self.embedding_model.embed(queries))

        dense_results_lists = []

        for emb in embeddings:
            results = await self.qdrant_client.query_points(
                collection_name="document_chunks",
                query=emb.tolist(),
                query_filter=query_filter,
                limit=10,
                with_payload=True,
            )

            formatted_results = []

            for r in results.points:
                payload = r.payload or {}

                formatted_results.append(
                    {
                        "chunk_id": r.id,
                        "chunk_text": payload.get("chunk_text", ""),
                        "char_offset_start": payload.get("char_offset_start", 0),
                        "char_offset_end": payload.get("char_offset_end", 0),
                        "score": r.score,
                    }
                )

            dense_results_lists.append(formatted_results)

        # 2. BM25 Search
        all_chunks = []
        offset = None

        while True:
            records, next_page_offset = await self.qdrant_client.scroll(
                collection_name="document_chunks",
                scroll_filter=query_filter,
                limit=1000,
                offset=offset,
                with_payload=True,
            )

            all_chunks.extend(records)
            offset = next_page_offset

            if offset is None:
                break

        sparse_results_lists = []

        if all_chunks:
            tokenized_corpus = [
                (r.payload or {}).get("chunk_text", "").lower().split()
                for r in all_chunks
            ]

            bm25 = BM25Okapi(tokenized_corpus)

            for q in queries:
                tokenized_query = q.lower().split()
                scores = bm25.get_scores(tokenized_query)

                top_10_indices = sorted(
                    range(len(scores)),
                    key=lambda i: scores[i],
                    reverse=True,
                )[:10]

                formatted_results = []

                for idx in top_10_indices:
                    if scores[idx] <= 0:
                        continue

                    r = all_chunks[idx]
                    payload = r.payload or {}

                    formatted_results.append(
                        {
                            "chunk_id": r.id,
                            "chunk_text": payload.get("chunk_text", ""),
                            "char_offset_start": payload.get("char_offset_start", 0),
                            "char_offset_end": payload.get("char_offset_end", 0),
                            "score": float(scores[idx]),
                        }
                    )

                sparse_results_lists.append(formatted_results)

        # 3. RRF Merge
        return self.rrf_merge(
            dense_results_lists,
            sparse_results_lists,
            top_k=top_k,
        )

    def rrf_merge(
        self,
        dense_lists: list[list[dict]],
        sparse_lists: list[list[dict]],
        top_k: int = 25,
    ) -> list[dict]:

        all_lists = dense_lists + sparse_lists
        rrf_scores = defaultdict(float)
        chunk_map = {}

        k = 60

        for lst in all_lists:
            for rank, chunk in enumerate(lst):
                chunk_id = chunk["chunk_id"]

                rrf_scores[chunk_id] += 1.0 / (k + rank + 1)
                chunk_map[chunk_id] = chunk

        sorted_chunks = sorted(
            rrf_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        top_chunks = []

        for chunk_id, rrf_score in sorted_chunks[:top_k]:
            chunk_data = chunk_map[chunk_id].copy()
            chunk_data["rrf_score"] = rrf_score
            top_chunks.append(chunk_data)

        return top_chunks

    async def rerank(
        self,
        query: str,
        chunks: list[dict],
        top_n: int = 5,
    ) -> list[dict]:

        if not self.cohere_client:
            logger.warning("Cohere client not initialized, returning chunks as-is")
            return chunks[:top_n]

        if not chunks:
            return []

        documents = [c["chunk_text"] for c in chunks]

        results = await self.cohere_client.v2.rerank(
            model="rerank-english-v3.0",
            query=query,
            documents=documents,
            top_n=top_n,
        )

        reranked = []

        for result in results.results:
            idx = result.index
            chunk = chunks[idx].copy()
            chunk["relevance_score"] = result.relevance_score
            reranked.append(chunk)

        return reranked