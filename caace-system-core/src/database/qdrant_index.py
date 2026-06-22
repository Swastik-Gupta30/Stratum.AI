"""
Qdrant vector database management module using AsyncQdrantClient.
"""
import logging
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models

from src.config import settings

logger = logging.getLogger(__name__)

class QdrantManager:
    """
    Manager class for Qdrant operations.
    """
    def __init__(self):
        self.client = AsyncQdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY if settings.QDRANT_API_KEY else None
        )
        
    async def initialize_collections(self) -> None:
        """
        Initializes the required collections with vector parameters and payload indexes.
        Collections: document_chunks, regulatory_knowledge, corrections.
        """
        logger.info("Initializing Qdrant collections...")
        
        collections = {
            "document_chunks": {
                "vector_size": 1536,
                "distance": models.Distance.COSINE,
                "indexes": [
                    ("event_id", models.PayloadSchemaType.KEYWORD),
                    ("document_type", models.PayloadSchemaType.KEYWORD),
                    ("tenant_id", models.PayloadSchemaType.KEYWORD),
                    ("item_section", models.PayloadSchemaType.KEYWORD),
                    ("contains_tables", models.PayloadSchemaType.BOOL)
                ]
            },
            "regulatory_knowledge": {
                "vector_size": 1536,
                "distance": models.Distance.COSINE,
                "indexes": [
                    ("jurisdiction", models.PayloadSchemaType.KEYWORD),
                    ("regulation_type", models.PayloadSchemaType.KEYWORD)
                ]
            },
            "corrections": {
                "vector_size": 1536,
                "distance": models.Distance.COSINE,
                "indexes": [
                    ("event_type", models.PayloadSchemaType.KEYWORD),
                    ("variable_key", models.PayloadSchemaType.KEYWORD),
                    ("company", models.PayloadSchemaType.KEYWORD)
                ]
            }
        }
        
        existing = await self.client.get_collections()
        existing_names = [col.name for col in existing.collections]
        
        for name, config in collections.items():
            if name not in existing_names:
                logger.info(f"Creating collection: {name}")
                await self.client.create_collection(
                    collection_name=name,
                    vectors_config=models.VectorParams(
                        size=config["vector_size"],
                        distance=config["distance"]
                    )
                )
                
                # Create payload indexes
                for index_field, index_type in config["indexes"]:
                    await self.client.create_payload_index(
                        collection_name=name,
                        field_name=index_field,
                        field_schema=index_type
                    )
            else:
                logger.info(f"Collection {name} already exists. Skipping creation.")
                
        logger.info("Qdrant collections initialized.")

    async def upsert_chunks(self, collection: str, points: list[dict]) -> None:
        """
        Upserts a list of points into a given collection.
        
        Args:
            collection (str): The name of the collection.
            points (list[dict]): A list of dictionaries representing points.
                                 Each dict should have 'id', 'vector', and 'payload'.
        """
        qdrant_points = [
            models.PointStruct(
                id=p["id"],
                vector=p["vector"],
                payload=p.get("payload", {})
            )
            for p in points
        ]
        await self.client.upsert(
            collection_name=collection,
            points=qdrant_points
        )
        logger.info(f"Upserted {len(points)} points to {collection}.")

    async def search(self, collection: str, query_vector: list[float], filters: dict, limit: int) -> list[dict]:
        """
        Searches the collection using the query vector and filters.
        
        Args:
            collection (str): The name of the collection.
            query_vector (list[float]): The vector to search for.
            filters (dict): Keyword filters to apply.
            limit (int): Max results to return.
            
        Returns:
            list[dict]: A list of results.
        """
        must_conditions = [
            models.FieldCondition(
                key=k,
                match=models.MatchValue(value=v)
            ) for k, v in filters.items()
        ]
        
        qdrant_filter = models.Filter(must=must_conditions) if must_conditions else None
        
        results = await self.client.query_points(
            collection_name=collection,
            query=query_vector,
            query_filter=qdrant_filter,
            limit=limit
        )
        
        return [
            {
                "id": res.id,
                "score": res.score,
                "payload": res.payload
            }
            for res in results.points
        ]

    async def health_check(self) -> bool:
        """
        Checks the health of the Qdrant connection.
        
        Returns:
            bool: True if healthy, False otherwise.
        """
        try:
            collections = await self.client.get_collections()
            return collections is not None
        except Exception as e:
            logger.error(f"Qdrant health check failed: {e}")
            return False
