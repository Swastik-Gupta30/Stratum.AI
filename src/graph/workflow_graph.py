import os
from typing import Literal
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.postgres import PostgresSaver
from src.graph.state_definitions import CorporateActionState

from src.graph.agent_nodes.supervisor_node import supervisor_router_node

# Stub nodes that just return the state unchanged with a log message

def extraction_analyst_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing extraction_analyst_node")
    return state

def quantitative_modeler_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing quantitative_modeler_node")
    return state

def compliance_auditor_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing compliance_auditor_node")
    return state

def review_synthesis_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing review_synthesis_node")
    return state

def human_review_placeholder_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing human_review_placeholder_node")
    return state

def global_error_handler_node(state: CorporateActionState) -> CorporateActionState:
    print("Executing global_error_handler_node")
    return state

builder = StateGraph(CorporateActionState)

# Define Nodes
builder.add_node("supervisor", supervisor_router_node)
builder.add_node("extractor", extraction_analyst_node)
builder.add_node("modeler", quantitative_modeler_node)
builder.add_node("auditor", compliance_auditor_node)
builder.add_node("synthesis", review_synthesis_node)
builder.add_node("human_review", human_review_placeholder_node)
builder.add_node("error_handler", global_error_handler_node)

builder.set_entry_point("supervisor")

def supervisor_routing_logic(state: CorporateActionState) -> Literal[
    "extractor", "modeler", "auditor", "synthesis", "error_handler"
]:
    # Iteration guard — prevents infinite loops
    if state.get("iteration_count", 0) > 3:
        return "error_handler"
    if state.get("critical_error"):
        return "error_handler"
    destination = state.get("routing_destination")
    if destination in ["extractor", "modeler", "auditor", "synthesis"]:
        return destination
    return "error_handler"

def synthesis_routing_logic(state: CorporateActionState) -> Literal[
    "human_review", "supervisor"
]:
    if len(state.get("compliance_flags", [])) > 3:
        return "supervisor"  # Route back for self-correction
    return "human_review"

# Define Edges
builder.add_conditional_edges("supervisor", supervisor_routing_logic)
builder.add_edge("extractor", "supervisor")
builder.add_edge("modeler", "supervisor")
builder.add_edge("auditor", "supervisor")
builder.add_conditional_edges("synthesis", synthesis_routing_logic)
builder.add_edge("human_review", END)
builder.add_edge("error_handler", END)

# Compile with HITL interrupt
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
try:
    from psycopg_pool import ConnectionPool
    pool = ConnectionPool(DATABASE_URL, check=False)
    memory = PostgresSaver(pool)
except Exception:
    from langgraph.checkpoint.memory import MemorySaver
    memory = MemorySaver()

graph = builder.compile(
    checkpointer=memory,
    interrupt_before=["human_review"]
)
