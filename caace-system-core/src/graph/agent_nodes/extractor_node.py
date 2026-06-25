import os
import json
import logging
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage

from src.graph.state_definitions import CorporateActionState, ExtractionOutput
from src.tools.query_rewriter import rewrite_query
from src.tools.hybrid_search import HybridSearchTool
from src.tools.context_pruner import prune_context

logger = logging.getLogger(__name__)

REQUIRED_VARIABLES = {
    "BUYBACK": [
        "buyback_price",
        "record_date",
        "entitlement_ratio_small",
        "entitlement_ratio_general",
        "acceptance_ratio_estimate",
        "buyback_size_crore",
        "tender_open_date",
        "tender_close_date"
    ],
    "OPEN_OFFER": [
        "offer_price",
        "offer_size_percent",
        "record_date",
        "tender_open_date",
        "tender_close_date",
        "acquirer_name",
        "floor_price_vwap_60day"
    ],
    "DEMERGER": [
        "swap_ratio",
        "appointed_date",
        "effective_date",
        "record_date",
        "demerged_entity_name",
        "resulting_entity_name"
    ],
    "RIGHTS_ISSUE": [
        "rights_ratio",
        "issue_price",
        "record_date",
        "open_date",
        "close_date",
        "rights_entitlement_ratio"
    ]
}

async def extraction_analyst_node(state: CorporateActionState) -> CorporateActionState:
    event_type = state.get("event_type")
    event_id = state.get("event_id", "UNKNOWN")
    ticker = state.get("ticker", "UNKNOWN")
    
    if event_type not in REQUIRED_VARIABLES:
        logger.error(f"Unknown event_type: {event_type}")
        state["routing_destination"] = "error_handler"
        state["critical_error"] = True
        return state

    required_vars = REQUIRED_VARIABLES[event_type]
    
    # Initialize tools
    api_key = os.getenv("GROQ_API_KEY")
    if api_key:
        groq_client = ChatGroq(model="llama-3.1-8b-instant", api_key=api_key)
    else:
        groq_client = None

    search_tool = HybridSearchTool()

    extracted_variables = state.get("extracted_variables", {})
    if not isinstance(extracted_variables, dict):
        extracted_variables = {}

    found_count = 0
    total_count = len(required_vars)

    for var_key in required_vars:
        # 1. Rewrite queries
        queries = await rewrite_query(var_key, event_type, ticker, groq_client)
        
        # 2. Search
        raw_md = state.get("raw_markdown", "").strip()
        if len(raw_md) > 100:
            # Bypass Qdrant for tests if raw markdown is provided directly
            context_str = raw_md
        else:
            # Hybrid search
            top_25 = await search_tool.search(queries, event_id, "default_tenant", top_k=25)
            # 3. Rerank top 25 to top 5
            top_5 = await search_tool.rerank(var_key, top_25, top_n=5)
            # Prune context
            pruned_top_5 = prune_context(top_5)
            context_str = "\n".join([f"Chunk {i+1}:\n{c['chunk_text']}" for i, c in enumerate(pruned_top_5)])
        
        # 4. Build extraction prompt
        prompt = f"""SYSTEM: You are a financial document extraction
specialist for Indian corporate actions.
Extract the exact value of {var_key} from
the provided document context.

Rules:
- Return ONLY a JSON object, nothing else.
- If found, set extraction_status to "FOUND".
- If not found, set extraction_status to "NOT_FOUND".
- Always include the exact citation sentence.
- Always include char_offset_start and char_offset_end
  from the chunk metadata.
- For numeric values, return only the number
  (no currency symbols, no commas).
- For dates, return ISO format: YYYY-MM-DD.
- For ratios, return as string "X:Y".

OUTPUT FORMAT:
{{
  "variable_key": "buyback_price",
  "extracted_value": 3150.00,
  "citation_source_text": "exact sentence here",
  "char_offset_start": 4510,
  "char_offset_end": 4600,
  "extraction_confidence": 0.97,
  "extraction_status": "FOUND"
}}

CONTEXT:
{context_str}"""

        # 5. Call Groq
        try:
            response = await groq_client.ainvoke([SystemMessage(content=prompt)])
            content = response.content.strip()
            if content.startswith("```json"):
                content = content[7:-3]
            elif content.startswith("```"):
                content = content[3:-3]
            data = json.loads(content)
            extraction = ExtractionOutput(**data)
            
            # 7. Check confidence and status
            if extraction.extraction_confidence < 0.70 or extraction.extraction_status == "NOT_FOUND":
                logger.info(f"Triggering adaptive retrieval for {var_key}")
                # ADAPTIVE RETRIEVAL
                if len(raw_md) > 100:
                    retry_ctx_str = raw_md
                else:
                    new_queries = [
                        f"{var_key} {event_type} detailed terms",
                        f"what is the {var_key} ratio price date",
                        f"schedule annexure {var_key}"
                    ]
                    retry_25 = await search_tool.search(new_queries, event_id, "default_tenant", top_k=25)
                    retry_5 = await search_tool.rerank(var_key, retry_25, top_n=5)
                    retry_pruned = prune_context(retry_5)
                    retry_ctx_str = "\n".join([f"Chunk {i+1}:\n{c['chunk_text']}" for i, c in enumerate(retry_pruned)])
                
                retry_prompt = prompt.replace(context_str, retry_ctx_str)
                retry_resp = await groq_client.ainvoke([SystemMessage(content=retry_prompt)])
                r_content = retry_resp.content.strip()
                if r_content.startswith("```json"):
                    r_content = r_content[7:-3]
                elif r_content.startswith("```"):
                    r_content = r_content[3:-3]
                retry_data = json.loads(r_content)
                retry_ext = ExtractionOutput(**retry_data)
                
                if retry_ext.extraction_status == "NOT_FOUND":
                    retry_ext.extraction_status = "NOT_FOUND"
                
                extraction = retry_ext

        except Exception as e:
            logger.error(f"Extraction failed for {var_key}: {e}")
            extraction = ExtractionOutput(
                variable_key=var_key,
                extracted_value="0",
                citation_source_text="",
                char_offset_start=0,
                char_offset_end=0,
                extraction_confidence=0.0,
                extraction_status="NOT_FOUND"
            )
            
        # 8. Append result
        extracted_variables[var_key] = extraction.model_dump()
        if extraction.extraction_status == "FOUND":
            found_count += 1
            
    state["extracted_variables"] = extracted_variables
    
    # After all variables processed
    compliance_flags = state.get("compliance_flags", [])
    if not isinstance(compliance_flags, list):
        compliance_flags = []
        
    for var_key in required_vars:
        var_data = extracted_variables.get(var_key, {})
        if var_data.get("extraction_status") == "NOT_FOUND":
            compliance_flags.append({
                "severity": "WARNING",
                "rule_key": "MISSING_EXTRACTION",
                "message": f"Could not extract: {var_key}",
                "affected_variable": var_key
            })
            
    state["compliance_flags"] = compliance_flags
    state["routing_destination"] = "modeler"
    
    logger.info(f"Extraction complete for {event_id}. Found: {found_count}/{total_count} variables.")
    
    return state
