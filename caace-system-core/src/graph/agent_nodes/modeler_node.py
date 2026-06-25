import logging
from datetime import datetime, date
from src.graph.state_definitions import CorporateActionState
from src.tools.sandbox_runtime import SecuritySandboxRunner
from src.tools.stock_price_fetcher import fetch_current_price

logger = logging.getLogger(__name__)

EVENT_TYPE_TO_FORMULA = {
    "BUYBACK": "BUYBACK",
    "OPEN_OFFER": "OPEN_OFFER",
    "DEMERGER": "DEMERGER",
    "RIGHTS_ISSUE": "RIGHTS_ISSUE",
    "MERGER_SCHEME": "MERGER_SCHEME"
}

def _clean_params(params: dict) -> dict:
    """
    Targeted normalization for retry after sandbox error.
    Strips currency symbols and commas from strings only.
    Does NOT stringify integers or Decimals.
    Removes None values.
    """
    cleaned = {}
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, str):
            v = v.replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
        cleaned[k] = v
    return cleaned

def _compute_days_to_close(extracted: dict, event_type: str) -> int | None:
    DATE_FIELD_MAP = {
        "BUYBACK": "tender_close_date",
        "OPEN_OFFER": "tender_close_date",
        "DEMERGER": "effective_date",
        "MERGER_SCHEME": "effective_date",
        "RIGHTS_ISSUE": "close_date"
    }
    field = DATE_FIELD_MAP.get(event_type)
    if not field:
        return None
        
    var = extracted.get(field, {})
    raw = var.get("extracted_value") if isinstance(var, dict) else var
    if not raw or not isinstance(raw, str):
        return None
        
    try:
        close_date = datetime.strptime(raw, "%Y-%m-%d").date()
        delta = (close_date - date.today()).days
        return max(delta, 1)
    except Exception:
        return None

def _build_params(extracted: dict, event_type: str, state: dict, days_to_close: int, current_price: str) -> dict:
    def get_val(key):
        var = extracted.get(key, {})
        return var.get("extracted_value") if isinstance(var, dict) else var
        
    base = {"days_to_close": days_to_close}
    
    if event_type == "BUYBACK":
        base.update({
            "buyback_price": get_val("buyback_price"),
            "current_market_price": current_price,
            "acceptance_ratio_estimate": get_val("acceptance_ratio_estimate"),
            "entitlement_ratio_small": get_val("entitlement_ratio_small")
        })
    elif event_type == "OPEN_OFFER":
        base.update({
            "offer_price": get_val("offer_price"),
            "current_market_price": current_price
        })
    elif event_type == "MERGER_SCHEME":
        base.update({
            "swap_ratio": get_val("swap_ratio"),
            "cash_per_share": get_val("cash_per_share") or "0",
            "consideration_type": get_val("consideration_type") or "SHARES"
        })
    elif event_type == "RIGHTS_ISSUE":
        base.update({
            "current_market_price": current_price,
            "issue_price": get_val("issue_price"),
            "rights_entitlement_ratio": get_val("rights_entitlement_ratio")
        })
    elif event_type == "DEMERGER":
        base.update({
            "current_market_price": current_price,
            "swap_ratio": get_val("swap_ratio"),
            "book_value_per_share": get_val("book_value_per_share"),
            "grey_market_price": get_val("grey_market_price")
        })
        
    return base

async def quantitative_modeler_node(state: CorporateActionState) -> CorporateActionState:
    event_type = state.get("event_type")
    extracted = state.get("extracted_variables", {})
    
    days_to_close = _compute_days_to_close(extracted, event_type)
    if days_to_close is None:
        days_to_close = 30
        flags = state.get("compliance_flags", [])
        flags.append({
            "severity": "WARNING",
            "rule_key": "MISSING_CLOSE_DATE",
            "message": "Close date missing or unparseable, defaulting to 30 days",
            "affected_variable": "days_to_close"
        })
        state["compliance_flags"] = flags
        
    ticker = state.get("ticker", "")
    current_price = await fetch_current_price(ticker) if ticker else "0"
    params = _build_params(extracted, event_type, state, days_to_close, current_price)
    
    if event_type == "MERGER_SCHEME":
        var = extracted.get("acquirer_ticker", {})
        acq_ticker = var.get("extracted_value") if isinstance(var, dict) else var
        if acq_ticker:
            params["acquirer_current_price"] = await fetch_current_price(acq_ticker)
        else:
            params["acquirer_current_price"] = "0"
        
        target_ticker = state.get("ticker", "")
        params["target_current_price"] = await fetch_current_price(target_ticker)
        
    formula_type = EVENT_TYPE_TO_FORMULA.get(event_type)
    if not formula_type:
        state["critical_error"] = True
        state["routing_destination"] = "error_handler"
        return state
        
    runner = SecuritySandboxRunner()
    result = runner.execute(formula_type, params)
    
    if "error" in result:
        logger.warning(f"Sandbox error: {result}. Retrying with cleaned params.")
        cleaned = _clean_params(params)
        result = runner.execute(formula_type, cleaned)
        if "error" in result:
            # Don't crash the pipeline on bad extraction data (e.g. malformed ratios).
            # Route to auditor, which will catch the missing yield and raise a MATH-001 critical flag.
            logger.error(f"Sandbox execution failed after retry: {result}")
            state["math_results"] = result
            state["routing_destination"] = "auditor"
            return state
            
    state["math_results"] = result
    state["routing_destination"] = "auditor"
    
    logger.info(f"Modeler complete. Gross yield: {result.get('gross_yield_percent')}%")
    return state
