import os
import pytest
from pydantic import ValidationError
from langchain_groq import ChatGroq

from src.tools.query_rewriter import rewrite_query
from src.tools.hybrid_search import HybridSearchTool
from src.tools.context_pruner import prune_context
from src.graph.state_definitions import ExtractionOutput
from src.graph.agent_nodes.extractor_node import REQUIRED_VARIABLES

@pytest.mark.asyncio
async def test_query_rewriter_returns_3_queries():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        pytest.skip("GROQ_API_KEY not set")
    groq_client = ChatGroq(model="llama-3.1-8b-instant", api_key=api_key)
    queries = await rewrite_query("buyback_price", "DLOO", "Reliance Industries", groq_client)
    assert isinstance(queries, list)
    assert len(queries) == 3
    for q in queries:
        assert isinstance(q, str)
        assert len(q.strip()) > 0

def test_rrf_scoring():
    list1 = [
        {"chunk_id": "chunk_A", "score": 0.9},
        {"chunk_id": "chunk_B", "score": 0.8},
        {"chunk_id": "chunk_C", "score": 0.7}
    ]
    list2 = [
        {"chunk_id": "chunk_B", "score": 0.95},
        {"chunk_id": "chunk_D", "score": 0.85},
        {"chunk_id": "chunk_A", "score": 0.75}
    ]
    list3 = [
        {"chunk_id": "chunk_E", "score": 0.88},
        {"chunk_id": "chunk_B", "score": 0.77}
    ]
    
    tool = HybridSearchTool()
    results = tool.rrf_merge([list1, list2], [list3], top_k=5)
    
    for i in range(len(results) - 1):
        assert results[i]["rrf_score"] >= results[i+1]["rrf_score"]
        
    chunk_ids = [r["chunk_id"] for r in results]
    assert "chunk_B" in chunk_ids
    assert "chunk_A" in chunk_ids

def test_context_pruner_removes_boilerplate():
    chunk_text = "Notwithstanding anything contained herein the buyback price is Rs. 3150 per share."
    chunks = [{"chunk_id": "1", "chunk_text": chunk_text}]
    
    pruned = prune_context(chunks)
    assert len(pruned) == 1
    text = pruned[0]["chunk_text"]
    
    assert "Notwithstanding anything contained herein" not in text
    assert "the buyback price is Rs. 3150 per share." in text

def test_extraction_output_model_validation():
    valid_data = {
        "variable_key": "buyback_price",
        "extracted_value": 3150.00,
        "citation_source_text": "Price is 3150.",
        "char_offset_start": 10,
        "char_offset_end": 20,
        "extraction_confidence": 0.95,
        "extraction_status": "FOUND"
    }
    obj = ExtractionOutput(**valid_data)
    assert obj.variable_key == "buyback_price"
    
    invalid_data = valid_data.copy()
    invalid_data["extraction_confidence"] = 1.05
    with pytest.raises(ValidationError):
        ExtractionOutput(**invalid_data)

def test_required_variables_coverage():
    assert "BUYBACK" in REQUIRED_VARIABLES
    assert "OPEN_OFFER" in REQUIRED_VARIABLES
    assert "DEMERGER" in REQUIRED_VARIABLES
    assert "RIGHTS_ISSUE" in REQUIRED_VARIABLES
    
    for event_type, vars_list in REQUIRED_VARIABLES.items():
        assert len(vars_list) >= 5
