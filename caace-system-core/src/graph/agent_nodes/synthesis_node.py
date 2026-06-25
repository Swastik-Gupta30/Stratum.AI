import json
import re
import os
import logging
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage
from src.graph.state_definitions import CorporateActionState

logger = logging.getLogger(__name__)

# Initialize LLM using the same pattern as extractor_node.py
api_key = os.getenv("GROQ_API_KEY")
if api_key:
    llm = ChatGroq(model="llama-3.1-8b-instant", api_key=api_key)
else:
    llm = None

def _clean_ev(extracted_variables: dict) -> dict:
    """Extract just the values from the nested extraction dict for the LLM prompt."""
    return {
        k: v.get("extracted_value")
        for k, v in extracted_variables.items()
        if isinstance(v, dict) and v.get("extraction_status") == "FOUND"
    }

def _build_fallback_output(event_id, event_type, ticker, has_critical, reason):
    return {
        "executive_summary": (
            f"SYNTHESIS_FAILED — {reason}. Manual review required for event {event_id}."
        ),
        "key_metrics": [],
        "arbitrage_assessment": "Not available — synthesis failed.",
        "compliance_summary": "Not available — synthesis failed.",
        "analyst_attention_items": [
            f"Synthesis LLM output could not be produced: {reason}. Review raw logs."
        ],
        "downstream_payload": {
            "event_id": event_id,
            "event_type": event_type,
            "ticker": ticker,
            "net_yield_percent": None,
            "annualized_yield_percent": None,
            "gross_spread_inr": None,
            "record_date": None,
            "tender_open": None,
            "tender_close": None,
            "has_critical_violation": has_critical,
            "approved": False,
            "compliance_clean": False
        }
    }

def _parse_llm_json(raw: str) -> dict:
    """Strip markdown fences if present, then parse JSON."""
    cleaned = re.sub(r'^```(?:json)?\s*', '', raw.strip())
    cleaned = re.sub(r'\s*```$', '', cleaned).strip()
    return json.loads(cleaned)

def _apply_anti_hallucination_guard(synthesis_output: dict) -> dict:
    """
    Detect hedging language in executive_summary that signals the LLM
    invented a number rather than using the provided data.
    Replace the offending sentence with a placeholder.
    """
    hallucination_signals = [
        "approximately", "roughly", "likely", "estimated to be",
        "probably", "around ₹", "approximately ₹", "about ₹"
    ]
    summary = synthesis_output.get("executive_summary", "")
    for signal in hallucination_signals:
        if signal.lower() in summary.lower():
            synthesis_output["executive_summary"] = re.sub(
                r'[^.!?]*' + re.escape(signal) + r'[^.!?]*[.!?]',
                '[Exact value unavailable — see extracted_variables field.] ',
                summary,
                flags=re.IGNORECASE
            ).strip()
            synthesis_output.setdefault("analyst_attention_items", []).append(
                f"Hallucination signal '{signal}' detected in executive_summary — sentence replaced."
            )
            break
    return synthesis_output

def review_synthesis_node(state: CorporateActionState) -> dict:
    event_id = state.get("event_id", "")
    event_type = state.get("event_type", "BUYBACK")
    ticker = state.get("ticker", "")
    extracted_variables = state.get("extracted_variables", {})
    math_results = state.get("math_results", {})
    compliance_flags = state.get("compliance_flags", [])
    has_critical = state.get("has_critical_compliance_violation", False)

    clean_vars = _clean_ev(extracted_variables)

    system_prompt = """You are a senior financial analyst specializing in Indian corporate actions.
Produce a precise, audit-ready JSON summary of the processed corporate action.

STRICT RULES:
1. Only use facts present in the provided extracted_variables and math_results JSON.
2. Never invent numbers, dates, or ratios not in the provided data.
3. If a field is null or missing, write exactly: "Not available in current extraction"
4. All monetary values must include the rupee symbol.
5. Use exact field values — do not round or paraphrase numbers differently.
6. Return ONLY valid JSON. No markdown fences, no preamble, no trailing explanation."""

    flag_summary = [
        {"rule_key": f["rule_key"], "severity": f["severity"], "message": f["message"]}
        for f in compliance_flags
    ]

    # Pre-resolve downstream payload values from state — never let the LLM infer these
    _net_yield   = math_results.get("net_yield_percent")
    _annualized  = math_results.get("annualized_yield_percent")
    _spread      = math_results.get("gross_spread")
    _record_date = clean_vars.get("record_date")
    _tender_open = clean_vars.get("tender_open_date")
    _tender_close = clean_vars.get("tender_close_date")

    def _j(v):
        """Serialize a value to JSON-safe literal (null if None, quoted if str)."""
        if v is None:
            return "null"
        if isinstance(v, str):
            return json.dumps(v)
        return str(v)

    user_prompt = f"""EVENT TYPE: {event_type}
TICKER: {ticker}

EXTRACTED VARIABLES (verified from filing):
{json.dumps(clean_vars, indent=2, default=str)}

MATH RESULTS (computed by deterministic sandbox):
{json.dumps(math_results, indent=2, default=str)}

COMPLIANCE FLAGS ({len(compliance_flags)} total, critical_violation={has_critical}):
{json.dumps(flag_summary, indent=2)}

Produce a JSON object with exactly these keys:
{{
  "executive_summary": "3 to 4 sentence plain English overview of this {event_type} corporate action, key financial terms, and the arbitrage opportunity present",
  "key_metrics": [
    {{"metric": "Buyback Price", "value": "rupee symbol and value per share", "source": "buyback_price"}},
    {{"metric": "Gross Yield", "value": "percentage value", "source": "gross_yield_percent"}},
    {{"metric": "Annualized Yield", "value": "percentage value", "source": "annualized_yield_percent"}},
    {{"metric": "Acceptance Ratio", "value": "percentage value", "source": "acceptance_ratio_estimate"}},
    {{"metric": "Tender Window", "value": "open date to close date", "source": "tender_dates"}}
  ],
  "arbitrage_assessment": "2 to 3 sentences on net yield, key risk factors, and whether this represents an actionable opportunity given current market conditions",
  "compliance_summary": "1 to 2 sentences summarizing compliance status, explicitly referencing the rule IDs that flagged issues if any",
  "analyst_attention_items": ["list each item requiring human verification — missing fields, WARNING flags, anything needing manual confirmation"],
  "downstream_payload": {{
    "event_id": "{event_id}",
    "event_type": "{event_type}",
    "ticker": "{ticker}",
    "net_yield_percent": {_j(_net_yield)},
    "annualized_yield_percent": {_j(_annualized)},
    "gross_spread_inr": {_j(_spread)},
    "record_date": {_j(_record_date)},
    "tender_open": {_j(_tender_open)},
    "tender_close": {_j(_tender_close)},
    "has_critical_violation": {str(has_critical).lower()},
    "approved": false,
    "compliance_clean": {str(not has_critical).lower()}
  }}
}}"""

    synthesis_output = None

    if llm:
        try:
            response = llm.invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt)
            ])
            synthesis_output = _parse_llm_json(response.content)

        except json.JSONDecodeError as e:
            logger.warning(f"Synthesis JSON parse failed on first attempt: {e}. Retrying.")
            try:
                retry_prompt = user_prompt + (
                    "\n\nCRITICAL: Your previous response was not valid JSON. "
                    "Return ONLY a raw JSON object. No markdown, no explanation, nothing else."
                )
                response = llm.invoke([
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=retry_prompt)
                ])
                synthesis_output = _parse_llm_json(response.content)
            except Exception as e2:
                logger.error(f"Synthesis retry also failed: {e2}")
                synthesis_output = _build_fallback_output(
                    event_id, event_type, ticker, has_critical, f"JSON parse error: {e2}"
                )
        except Exception as e:
            logger.error(f"Synthesis LLM call failed entirely: {e}")
            synthesis_output = _build_fallback_output(
                event_id, event_type, ticker, has_critical, f"LLM call error: {e}"
            )
    else:
        logger.error("LLM not initialized in synthesis node.")
        synthesis_output = _build_fallback_output(
            event_id, event_type, ticker, has_critical, "LLM not initialized"
        )

    synthesis_output = _apply_anti_hallucination_guard(synthesis_output)

    net_yield = synthesis_output.get("downstream_payload", {}).get("net_yield_percent")
    logger.info(
        f"Synthesis complete for {event_id}. "
        f"Net yield in payload: {net_yield}%. "
        f"Critical violation: {has_critical}."
    )

    return {
        "synthesis_output": synthesis_output,
        "synthesis_complete": True,
        "routing_destination": "human_review"
    }

def synthesis_routing_logic(state: CorporateActionState) -> str:
    """
    Conditional edge function called by LangGraph after synthesis node.
    Determines whether to pause at human_review or route back to supervisor
    for a self-correction attempt.

    Self-correction is only attempted for fixable CRITICAL flags (not missing
    record_date or partial field coverage — those require a human, not re-extraction).
    Self-correction is skipped if we are already at iteration 2 or above to
    prevent synthesis looping back into supervisor indefinitely.
    """
    flags = state.get("compliance_flags", [])
    iteration_count = state.get("iteration_count", 0)

    non_fixable_rule_keys = {"SEBI-002", "DATA-001"}
    fixable_criticals = [
        f for f in flags
        if f.get("severity") == "CRITICAL"
        and f.get("rule_key") not in non_fixable_rule_keys
    ]

    if fixable_criticals and iteration_count < 2:
        logger.info(
            f"Synthesis routing back to supervisor for self-correction. "
            f"Fixable critical rules: {[f['rule_key'] for f in fixable_criticals]}"
        )
        return "supervisor"

    return "human_review"
