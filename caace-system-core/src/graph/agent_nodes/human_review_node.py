import logging
from src.graph.state_definitions import CorporateActionState

logger = logging.getLogger(__name__)

def human_review_placeholder_node(state: CorporateActionState) -> dict:
    """
    HITL checkpoint node.

    LangGraph pauses BEFORE this node executes due to interrupt_before=["human_review"]
    in graph.compile(). This function body only runs when the graph is explicitly
    resumed after analyst approval via the Phase 4 approval API endpoint.

    Phase 4 will add:
      - UPDATE corporate_action_events SET processing_status = 'HUMAN_REVIEW'
      - PUBLISH to Redis pub/sub channel for WebSocket notification to React dashboard
    """
    event_id = state.get("event_id", "")
    synthesis = state.get("synthesis_output", {})
    downstream = synthesis.get("downstream_payload", {})

    logger.info(f"HUMAN REVIEW CHECKPOINT executing for event {event_id}")
    logger.info(f"Pending analyst approval")
    logger.info(f"Net yield: {downstream.get('net_yield_percent')}%")
    logger.info(f"Compliance clean: {downstream.get('compliance_clean')}")
    logger.info(f"Has critical violation: {downstream.get('has_critical_violation')}")

    return {
        "routing_destination": "human_review",
        "human_review_notes": f"Awaiting analyst approval. Event: {event_id}"
    }
