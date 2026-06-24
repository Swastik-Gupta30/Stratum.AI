# CAACE Project - Phase 3 Overview

This document summarizes the progress made in Phase 3 of the CAACE project up to the implementation of the Extraction Analyst Node.

## Phase 3 Foundation

### 1. State Management (`src/graph/state_definitions.py`)
- Created the core `CorporateActionState` (TypedDict) which acts as the central data contract for the LangGraph workflow.
- Defined Pydantic models for structured data validation:
  - `BuybackParameters`
  - `ExtractionOutput` (with strict boundaries on `extraction_confidence`)
  - `ComplianceFlag`

### 2. Graph Skeleton (`src/graph/workflow_graph.py`)
- Implemented the structural LangGraph workflow, bringing together the Supervisor and all modular agents.
- Defined all agent nodes (`supervisor`, `extractor`, `modeler`, `auditor`, `synthesis`, `human_review`, `error_handler`).
- Initialized state persistence using `PostgresSaver` (with seamless fallback to `MemorySaver` in headless/test environments).
- Integrated Human-in-the-Loop (HITL) by setting an `interrupt_before=["human_review"]` checkpoint.

## Node Implementations

### 1. Supervisor Router Node (`src/graph/agent_nodes/supervisor_node.py`)
- Implemented as a pure deterministic Python gatekeeper.
- Enforces strict cyclic limits:
  - Guards against infinite loops (`iteration_count > 3` routes directly to `error_handler`).
  - Checks for critical pipeline failures (`critical_error == True`).
  - Routes correctly between `extractor`, `modeler`, `auditor`, and `synthesis` nodes based on pipeline state.

### 2. Extraction Analyst Node (`src/graph/agent_nodes/extractor_node.py`)
- Acts as the core retrieval and extraction engine using adaptive search.
- **Variable Schemas Registered:** Handles `BUYBACK`, `OPEN_OFFER`, `DEMERGER`, and `RIGHTS_ISSUE` dynamically.
- **Workflow Pipeline:**
  1. **Query Rewriter:** Uses Groq (`llama-3.1-8b-instant`) to generate three semantically diverse queries (formal SEBI, practitioner, statutory reference) for each required variable.
  2. **Hybrid Search Tool:**
     - **Dense Search:** Vector search on Qdrant using FastEmbed (`BAAI/bge-small-en-v1.5`, 384d).
     - **Sparse Search:** BM25 lexical search executed locally on fetched chunks via `rank_bm25` (eliminating redundant Postgres calls).
  3. **Reciprocal Rank Fusion (RRF):** Intelligently merges dense and sparse results with score decay formatting (`k=60`).
  4. **Cohere Reranking:** Narrows the top 25 RRF-merged chunks to the top 5 chunks via `rerank-english-v3.0`.
  5. **Context Pruning:** Strips heavy legal boilerplate language out of context windows using regex to boost LLM precision.
  6. **Extraction & Adaptive Fallback:** Generates exact answers, JSON formatting, and bounding metadata. If confidence falls below `0.70`, or variables are not found, triggers a recursive adaptive fallback retrieval cycle to expand query scopes automatically before abandoning the variable.

## Tooling & Utilities (`src/tools/`)
- `query_rewriter.py`: Standalone async query generator.
- `hybrid_search.py`: Standalone async orchestration tool for Qdrant vector retrieval, local BM25 scoring, RRF, and Cohere API calls.
- `context_pruner.py`: Lightweight regex processor for filtering noise out of raw text blocks.

## Testing Suite (`tests/`)
- Integration and unit test coverage established natively through `pytest-asyncio`.
- `test_graph_foundation.py`: End-to-end tests validating checkpoint configurations and graph cycler loops.
- `test_supervisor_node.py`: 6 test cases confirming pure router gatekeeping bounds.
- `test_extractor_node.py`: Deep suite covering hybrid RRF mathematical ranking, boilerplate pruning, strict Pydantic model instantiations, and API request schemas.
