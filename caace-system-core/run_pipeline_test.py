from dotenv import load_dotenv

# Load unified environment variables
load_dotenv()
import asyncio
import json
import logging
from src.graph.workflow_graph import graph
from src.graph.state_definitions import CorporateActionState


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

import sys

async def run_test(event_id: str):
    logger.info(f"Running pipeline test for event_id: {event_id}")
    
    state = CorporateActionState(
        event_id=event_id,
        event_type="BUYBACK",
        ticker="RELIANCE",
        current_market_price="2890.50",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        synthesis_output={},
        synthesis_complete=False,
        compliance_audit_complete=False,
        has_critical_compliance_violation=False,
        iteration_count=0,
        routing_destination="extractor",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )

    config = {"configurable": {"thread_id": "test_script_run_1"}}

    logger.info("Starting pipeline execution...")
    
    async for event in graph.astream(state, config, stream_mode="values"):
        node = event.get("routing_destination", "unknown")
        iteration = event.get("iteration_count", 0)

        logger.info("=" * 80)
        logger.info(f"Node: {node} | Iteration: {iteration}")
        logger.info("-" * 40)

        ev = event.get("extracted_variables", {})
        if ev:
            logger.info(f"EXTRACTED VARIABLES:\n{json.dumps(ev, indent=2, default=str)}")
            logger.info("-" * 40)

        math = event.get("math_results", {})
        if math:
            logger.info(f"MATH RESULTS:\n{json.dumps(math, indent=2, default=str)}")
            logger.info("-" * 40)

        flags = event.get("compliance_flags", [])
        if flags:
            logger.info(f"COMPLIANCE FLAGS ({len(flags)} total):")
            for f in flags:
                logger.info(f"  [{f['severity']}] {f['rule_key']}: {f['message']}")
            logger.info("-" * 40)

        synth = event.get("synthesis_output", {})
        if synth:
            logger.info("SYNTHESIS OUTPUT:")
            logger.info(f"  Executive summary: {synth.get('executive_summary', '')}")
            logger.info(f"  Arbitrage assessment: {synth.get('arbitrage_assessment', '')}")
            logger.info(f"  Compliance summary: {synth.get('compliance_summary', '')}")
            items = synth.get("analyst_attention_items", [])
            if items:
                logger.info("  Analyst attention items:")
                for item in items:
                    logger.info(f"    - {item}")
            dp = synth.get("downstream_payload", {})
            if dp:
                logger.info(f"  Downstream payload:\n{json.dumps(dp, indent=6, default=str)}")
            logger.info("-" * 40)

        logger.info("=" * 80)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: py run_pipeline_test.py <EVENT_ID>")
        print("Example: py run_pipeline_test.py 550e8400-e29b-41d4-a716-446655440000")
        sys.exit(1)
        
    event_id = sys.argv[1]
    asyncio.run(run_test(event_id))
