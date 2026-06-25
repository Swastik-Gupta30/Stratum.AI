import pytest
from src.graph.state_definitions import CorporateActionState
from src.graph.agent_nodes.supervisor_node import supervisor_router_node
from src.graph.workflow_graph import supervisor_routing_logic

def test_supervisor_routes_to_extractor():
    state = CorporateActionState(
        event_id="evt_123",
        ticker="TICKER",
        event_type="BUYBACK",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="extractor",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    result = supervisor_router_node(state)
    assert result["routing_destination"] == "extractor"
    assert result["iteration_count"] == 1

def test_supervisor_routes_to_error_on_max_iterations():
    state = CorporateActionState(
        event_id="evt_123",
        ticker="TICKER",
        event_type="BUYBACK",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=4,
        routing_destination="extractor",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    result = supervisor_router_node(state)
    assert result["routing_destination"] == "error_handler"
    assert result["critical_error"] is True

def test_supervisor_routes_to_error_on_critical_flag():
    state = CorporateActionState(
        event_id="evt_123",
        ticker="TICKER",
        event_type="BUYBACK",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="extractor",
        critical_error=True,
        human_review_notes="",
        correction_history=[]
    )
    result = supervisor_router_node(state)
    assert result["routing_destination"] == "error_handler"

def test_supervisor_routes_to_error_on_invalid_destination():
    state = CorporateActionState(
        event_id="evt_123",
        ticker="TICKER",
        event_type="BUYBACK",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="invalid_node",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    result = supervisor_router_node(state)
    assert result["routing_destination"] == "error_handler"
    assert result["critical_error"] is True

def test_supervisor_increments_iteration_count():
    state = CorporateActionState(
        event_id="evt_123",
        ticker="TICKER",
        event_type="BUYBACK",
        raw_markdown="",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=1,
        routing_destination="modeler",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    result = supervisor_router_node(state)
    assert result["iteration_count"] == 2

def test_routing_logic_function_all_valid_destinations():
    valid_dests = ["extractor", "modeler", "auditor", "synthesis"]
    for dest in valid_dests:
        state = CorporateActionState(
            event_id="evt_123",
            ticker="TICKER",
            event_type="BUYBACK",
            raw_markdown="",
            extracted_variables={},
            math_results={},
            compliance_flags=[],
            iteration_count=0,
            routing_destination=dest,
            critical_error=False,
            human_review_notes="",
            correction_history=[]
        )
        assert supervisor_routing_logic(state) == dest
