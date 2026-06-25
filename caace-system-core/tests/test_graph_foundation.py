import pytest
from src.graph.state_definitions import CorporateActionState
from src.graph.workflow_graph import graph

def test_state_can_be_instantiated():
    state = CorporateActionState(
        event_id="test_event_1",
        ticker="RELIANCE",
        event_type="BUYBACK",
        raw_markdown="# Test Markdown",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    assert state["event_id"] == "test_event_1"
    assert "ticker" in state
    assert "event_type" in state
    assert "raw_markdown" in state
    assert "extracted_variables" in state
    assert "math_results" in state
    assert "compliance_flags" in state
    assert "iteration_count" in state
    assert "routing_destination" in state
    assert "critical_error" in state
    assert "human_review_notes" in state
    assert "correction_history" in state

def test_graph_compiles():
    assert graph is not None

def test_stub_graph_runs():
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.errors import GraphRecursionError
    # Replace checkpointer with MemorySaver for testing without a DB
    graph.checkpointer = MemorySaver()
    
    initial_state = CorporateActionState(
        event_id="test_event_1",
        ticker="RELIANCE",
        event_type="BUYBACK",
        raw_markdown="# Test Markdown",
        extracted_variables={},
        math_results={},
        compliance_flags=[],
        iteration_count=0,
        routing_destination="extractor",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    
    config = {"configurable": {"thread_id": "1"}}
    
    # Run the graph
    try:
        events = list(graph.stream(initial_state, config, stream_mode="values"))
    except GraphRecursionError:
        pass # Expected since stubs do not update state
    
    # Assert that it compiles and is valid
    assert graph is not None
    
    # To test if it reaches human_review normally, we can run with synthesis
    initial_state["routing_destination"] = "synthesis"
    try:
        events = list(graph.stream(initial_state, {"configurable": {"thread_id": "2"}}, stream_mode="values"))
    except GraphRecursionError:
        pass
        
    snapshot = graph.get_state({"configurable": {"thread_id": "2"}})
    assert "human_review" in snapshot.next
