import logging
from src.graph.state_definitions import CorporateActionState

logger = logging.getLogger(__name__)

def supervisor_router_node(state: CorporateActionState) -> CorporateActionState:
    # 1. Increment state["iteration_count"] by 1.
    iteration = state.get("iteration_count", 0) + 1
    state["iteration_count"] = iteration

    event_id = state.get("event_id", "UNKNOWN")

    # 2. If state["iteration_count"] > 3:
    if iteration > 3:
        state["routing_destination"] = "error_handler"
        state["critical_error"] = True
        logger.warning(f"Max iterations exceeded for event {event_id}")
        return state

    # 3. If state["critical_error"] is True:
    if state.get("critical_error"):
        state["routing_destination"] = "error_handler"
        return state

    # 4. Read state["routing_destination"].
    destination = state.get("routing_destination")
    valid_destinations = ["extractor", "modeler", "auditor", "synthesis", "error_handler"]

    # 5. If routing_destination is not in the valid list:
    if destination not in valid_destinations:
        state["routing_destination"] = "error_handler"
        state["critical_error"] = True
        logger.error(f"Invalid routing destination: {destination}")
        return state

    # 6. Log INFO
    logger.info(f"Supervisor routing to {destination}, iteration {iteration}, event {event_id}")

    # 7. Return state unchanged
    return state
