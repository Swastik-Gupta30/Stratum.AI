"""
Idempotent setup script to initialize the CAACE database and services.
"""
import asyncio
import os
import json
import logging
from src.database.pg_connection import get_db_connection, run_migration, health_check as pg_health_check
from src.database.qdrant_index import QdrantManager
from src.database.redis_client import RedisManager

# Configure root logger to output to console for the setup script
logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

async def seed_challenge_mitigations():
    """
    Seeds the challenge_mitigations table with records from Blueprint Section 18.
    """
    logger.info("Seeding challenge_mitigations...")
    challenges = [
        {
            "challenge_key": "TABLE_PARSING",
            "challenge_description": "Ingestion Failures — Table Alignment & Column Splitting",
            "mitigation_steps": ["Use layout-aware parsers (LlamaParse, Marker, PDFPlumber)", "Recognize tables and output structured Markdown arrays", "Post-extraction Pydantic schema validation"],
            "applies_to_agent": "Extraction Analyst"
        },
        {
            "challenge_key": "RETRIEVAL_JARGON",
            "challenge_description": "Retrieval Failures — Needle in a Haystack & Jargon Shifting",
            "mitigation_steps": ["Deploy hybrid search (Dense + BM25)", "Use query rewriting to generate 3 semantically diverse variants", "Apply Cohere Rerank v3", "Implement adaptive retrieval with automatic fallback if confidence < 0.70"],
            "applies_to_agent": "Extraction Analyst"
        },
        {
            "challenge_key": "CITATION_DRIFT",
            "challenge_description": "Citation Offsets Drift",
            "mitigation_steps": ["Maintain bidirectional character offset mapping between original PDF and parsed Markdown", "Perform offset calculations on the final rendered text representation directly"],
            "applies_to_agent": "Ingestion Service"
        },
        {
            "challenge_key": "NUMERIC_FORMAT",
            "challenge_description": "Mathematical Formatting & Normalization Errors",
            "mitigation_steps": ["Enforce strict Pydantic validation schemas", "Require raw Decimal or float types", "Normalization layer to strip currency symbols, commas, and text representations"],
            "applies_to_agent": "Quantitative Modeler"
        },
        {
            "challenge_key": "ROUTING_LOOP",
            "challenge_description": "LangGraph Infinite Loop States (Routing Loops)",
            "mitigation_steps": ["Implement a strict iteration_count field in CorporateActionState", "Force-exit to error_handler node after 3 iterations", "Log iteration data to LangSmith"],
            "applies_to_agent": "Supervisor Router"
        },
        {
            "challenge_key": "SANDBOX_LEAK",
            "challenge_description": "Sandbox Container Management & Memory Leaks",
            "mitigation_steps": ["Use a pool of pre-warmed, reusable sandbox containers with strict timeout limits (5 seconds)", "Automatic garbage-collection tasks", "Cron job to scan and kill orphaned containers every 60 seconds", "Prometheus alerts if container count exceeds pool size"],
            "applies_to_agent": "Quantitative Modeler"
        },
        {
            "challenge_key": "MISSING_SECTIONS",
            "challenge_description": "Data Quality & Missing Sections",
            "mitigation_steps": ["Mark fields as required or optional in extraction schema", "Route optional missing fields to human review with MISSING_DATA flag"],
            "applies_to_agent": "Extraction Analyst"
        },
        {
            "challenge_key": "RULE_CONFLICT",
            "challenge_description": "Compliance Rule Overfitting",
            "mitigation_steps": ["Regulatory rules always take priority", "Validate custom rules during creation in the dashboard UI", "Reject conflicting rules with an explanation"],
            "applies_to_agent": "Compliance Auditor"
        }
    ]

    upsert_query = """
    INSERT INTO challenge_mitigations (challenge_key, challenge_description, mitigation_steps, applies_to_agent)
    VALUES ($1, $2, $3::jsonb, $4)
    ON CONFLICT (challenge_key) DO NOTHING;
    """

    async with get_db_connection() as conn:
        for c in challenges:
            await conn.execute(
                upsert_query,
                c["challenge_key"],
                c["challenge_description"],
                json.dumps(c["mitigation_steps"]),
                c["applies_to_agent"]
            )
    logger.info("Successfully seeded challenge_mitigations.")

async def main():
    print("=========================================================")
    print("Starting CAACE Phase 1 Setup...")
    print("=========================================================\n")
    
    # 1. PostgreSQL Schema
    print("[1/5] Checking PostgreSQL Health...")
    pg_ok = await pg_health_check()
    if not pg_ok:
        print("ERROR: PostgreSQL health check failed.")
        return
    print("PostgreSQL connection healthy.\n")
    
    print("[2/5] Running PostgreSQL Migrations...")
    migration_path = os.path.join(os.path.dirname(__file__), "migrations", "001_initial_schema.sql")
    await run_migration(migration_path)
    
    migration_path_2 = os.path.join(os.path.dirname(__file__), "migrations", "002_phase2_schema.sql")
    await run_migration(migration_path_2)
    print("Migrations executed successfully.\n")
    
    print("[3/5] Seeding Challenge Mitigations...")
    await seed_challenge_mitigations()
    print("Challenges seeded successfully.\n")
    
    # 2. Qdrant
    print("[4/5] Initializing Qdrant Collections...")
    q_mgr = QdrantManager()
    q_ok = await q_mgr.health_check()
    if not q_ok:
        print("ERROR: Qdrant health check failed.")
        return
    await q_mgr.initialize_collections()
    print("Qdrant collections initialized.\n")
    
    # 3. Redis
    print("[5/5] Checking Redis Health...")
    r_mgr = RedisManager()
    r_ok = await r_mgr.health_check()
    if not r_ok:
        print("ERROR: Redis health check failed.")
        return
    print("Redis connection healthy.\n")
    
    print("=========================================================")
    print("Setup Completed Successfully!")
    print("=========================================================")

if __name__ == "__main__":
    asyncio.run(main())
