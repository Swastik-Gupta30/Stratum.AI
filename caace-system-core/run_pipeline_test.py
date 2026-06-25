import asyncio
import json
import logging
from src.graph.workflow_graph import graph
from src.graph.state_definitions import CorporateActionState
from dotenv import load_dotenv

# Load unified environment variables
load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

import sys

async def run_test(event_id: str):
    logger.info(f"Running pipeline test for event_id: {event_id}")
    
    # State setup with empty raw_markdown to force Qdrant search
    state = CorporateActionState(
        event_id=event_id,
        event_type="BUYBACK",
        ticker="RELIANCE",
        current_market_price="2890.50",
        raw_markdown="", # Empty forces extractor_node.py to query Qdrant
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="extractor",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )

    config = {"configurable": {"thread_id": "test_script_run_1"}}

    logger.info("Starting pipeline execution...")
    
    # We use stream so we can observe the state changes after each node
    async for event in graph.astream(state, config, stream_mode="values"):
        logger.info("=" * 80)
        logger.info(f"Node: {event.get('routing_destination', 'unknown')}")
        logger.info(f"Iteration: {event.get('iteration_count', 0)}")
        logger.info("-" * 40)
        logger.info(f"EXTRACTED VARIABLES: {json.dumps(event.get('extracted_variables', {}), indent=2)}")
        logger.info("-" * 40)
        logger.info(f"MATH RESULTS: {json.dumps(event.get('math_results', {}), indent=2, default=str)}")
        logger.info("=" * 80)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: py run_pipeline_test.py <EVENT_ID>")
        print("Example: py run_pipeline_test.py 550e8400-e29b-41d4-a716-446655440000")
        sys.exit(1)
        
    event_id = sys.argv[1]
    asyncio.run(run_test(event_id))
