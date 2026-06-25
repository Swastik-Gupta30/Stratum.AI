import os
import json
import sys
from decimal import Decimal, ROUND_HALF_UP

def parse_ratio(ratio_str: str) -> Decimal:
    if ":" not in ratio_str:
        raise ValueError("Ratio format must be 'X:Y'")
    parts = ratio_str.split(":")
    if len(parts) != 2:
        raise ValueError("Ratio format must be 'X:Y'")
    numerator = Decimal(parts[0].strip())
    denominator = numerator + Decimal(parts[1].strip())
    return numerator / denominator

def calculate_buyback(params: dict) -> dict:
    buyback_price = Decimal(params["buyback_price"])
    market_price = Decimal(params["current_market_price"])
    days_to_close = int(params["days_to_close"])
    
    if "entitlement_ratio_small" in params and params["entitlement_ratio_small"]:
        acceptance_ratio = parse_ratio(str(params["entitlement_ratio_small"]))
    else:
        acceptance_ratio = Decimal(params["acceptance_ratio_estimate"])
        
    accepted_payout = buyback_price * acceptance_ratio
    unaccepted_value = market_price * (Decimal("1") - acceptance_ratio)
    blended_value = accepted_payout + unaccepted_value
    
    gross_yield = ((blended_value - market_price) / market_price) * Decimal("100")
    net_yield = gross_yield
    
    if days_to_close > 0:
        annualized = gross_yield * Decimal("365") / Decimal(days_to_close)
    else:
        annualized = None
        
    gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    if annualized is not None:
        annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    blended_value = blended_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    
    return {
        "status": "SUCCESS",
        "gross_yield_percent": float(gross_yield),
        "net_yield_percent": float(net_yield),
        "annualized_yield_percent": float(annualized) if annualized is not None else None,
        "implied_value": float(blended_value),
        "tax_treatment": "Section 115QA: Zero tax at shareholder level",
        "formula_used": "BLENDED_VALUE_BUYBACK",
        "gross_spread": float((blended_value - market_price).quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
        "market_price": float(market_price),
        "days_to_close": days_to_close,
        "scenario_breakdown": {
            "accepted_portion": str(accepted_payout.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
            "unaccepted_portion": str(unaccepted_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
            "acceptance_ratio_used": str(acceptance_ratio.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP))
        }
    }

def calculate_open_offer(params: dict) -> dict:
    offer_price = Decimal(params["offer_price"])
    market_price = Decimal(params["current_market_price"])
    days_to_close = int(params["days_to_close"])
    
    entitlement = Decimal("0.26")
    blended = (offer_price * entitlement) + (market_price * (Decimal("1") - entitlement))
    
    gross_yield = ((blended - market_price) / market_price) * Decimal("100")
    gain_per_share = blended - market_price
    
    if gain_per_share > 0:
        tax_per_share = gain_per_share * Decimal("0.125")
    else:
        tax_per_share = Decimal("0")
        
    net_gain = gain_per_share - tax_per_share
    net_yield = (net_gain / market_price) * Decimal("100")
    
    if days_to_close > 0:
        annualized = gross_yield * Decimal("365") / Decimal(days_to_close)
    else:
        annualized = None
        
    gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    if annualized is not None:
        annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    blended = blended.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    
    return {
        "status": "SUCCESS",
        "gross_yield_percent": float(gross_yield),
        "net_yield_percent": float(net_yield),
        "annualized_yield_percent": float(annualized) if annualized is not None else None,
        "implied_value": float(blended),
        "tax_treatment": "LTCG 12.5% on gains above ₹1.25L exemption",
        "formula_used": "SEBI_OPEN_OFFER_BLENDED",
        "gross_spread": float(gain_per_share.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
        "market_price": float(market_price),
        "days_to_close": days_to_close,
        "scenario_breakdown": {
            "tax_per_share_estimated": str(tax_per_share.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP))
        }
    }

def calculate_scheme_swap(params: dict) -> dict:
    swap_ratio = Decimal(params["swap_ratio"])
    acquirer_price = Decimal(params["acquirer_current_price"])
    target_price = Decimal(params["target_current_price"])
    days_to_close = int(params["days_to_close"])
    
    cash_component = Decimal(params.get("cash_per_share", "0"))
    consideration_type = params.get("consideration_type", "SHARES")
    
    implied_value = (swap_ratio * acquirer_price) + cash_component
    gross_spread = implied_value - target_price
    gross_yield = (gross_spread / target_price) * Decimal("100")
    
    if days_to_close > 0:
        annualized = gross_yield * Decimal("365") / Decimal(days_to_close)
    else:
        annualized = None
        
    if consideration_type == "SHARES":
        net_yield = gross_yield
        tax_note = "Section 47: No tax on share-for-share exchange"
    else:
        net_yield = gross_yield * Decimal("0.875")
        tax_note = "LTCG 12.5% on cash consideration"
        
    gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    if annualized is not None:
        annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    implied_value = implied_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    gross_spread = gross_spread.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    
    return {
        "status": "SUCCESS",
        "gross_yield_percent": float(gross_yield),
        "net_yield_percent": float(net_yield),
        "annualized_yield_percent": float(annualized) if annualized is not None else None,
        "implied_value": float(implied_value),
        "tax_treatment": tax_note,
        "formula_used": "SCHEME_SWAP_IMPLIED_VALUE",
        "gross_spread": float(gross_spread),
        "market_price": float(target_price),
        "days_to_close": days_to_close,
        "scenario_breakdown": {
            "cash_component": str(cash_component.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
            "consideration_type": consideration_type
        }
    }

def calculate_rights_issue(params: dict) -> dict:
    market_price = Decimal(params["current_market_price"])
    issue_price = Decimal(params["issue_price"])
    days_to_close = int(params["days_to_close"])
    
    ratio_str = str(params["rights_entitlement_ratio"])
    parts = ratio_str.split(":")
    new_shares = Decimal(parts[0].strip())
    old_shares = Decimal(parts[1].strip())
    
    terp = ((market_price * old_shares) + (issue_price * new_shares)) / (old_shares + new_shares)
    rights_value = market_price - terp
    
    gross_yield = (rights_value / market_price) * Decimal("100")
    net_yield = gross_yield * Decimal("0.875")
    
    if days_to_close > 0:
        annualized = gross_yield * Decimal("365") / Decimal(days_to_close)
    else:
        annualized = None
        
    gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    if annualized is not None:
        annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    terp = terp.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    rights_value = rights_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    
    return {
        "status": "SUCCESS",
        "gross_yield_percent": float(gross_yield),
        "net_yield_percent": float(net_yield),
        "annualized_yield_percent": float(annualized) if annualized is not None else None,
        "implied_value": float(terp),
        "tax_treatment": "LTCG 12.5% on rights entitlement gains",
        "formula_used": "TERP_RIGHTS_ISSUE",
        "gross_spread": float(rights_value),
        "market_price": float(market_price),
        "days_to_close": days_to_close,
        "scenario_breakdown": {
            "terp": str(terp),
            "rights_value_per_share": str(rights_value),
            "issue_price": str(issue_price.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
            "profitable_to_subscribe": bool(issue_price < terp)
        }
    }

def calculate_demerger(params: dict) -> dict:
    current_price = Decimal(params["current_market_price"])
    swap_ratio = Decimal(params["swap_ratio"])
    book_value = Decimal(params["book_value_per_share"])
    days_to_close = int(params["days_to_close"])
    
    if "grey_market_price" in params and params["grey_market_price"] is not None:
        estimated_listing_price = Decimal(params["grey_market_price"])
        price_source = "grey_market"
    else:
        estimated_listing_price = book_value
        price_source = "book_value_estimate"
        
    demerger_value = swap_ratio * estimated_listing_price
    parent_retained = current_price - (swap_ratio * book_value)
    sum_of_parts = parent_retained + demerger_value
    
    arbitrage_gap = sum_of_parts - current_price
    gross_yield = (arbitrage_gap / current_price) * Decimal("100")
    net_yield = gross_yield
    
    if days_to_close > 0:
        annualized = gross_yield * Decimal("365") / Decimal(days_to_close)
    else:
        annualized = None
        
    gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    if annualized is not None:
        annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    demerger_value = demerger_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    parent_retained = parent_retained.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    sum_of_parts = sum_of_parts.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    arbitrage_gap = arbitrage_gap.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
    
    return {
        "status": "SUCCESS",
        "gross_yield_percent": float(gross_yield),
        "net_yield_percent": float(net_yield),
        "annualized_yield_percent": float(annualized) if annualized is not None else None,
        "implied_value": float(sum_of_parts),
        "tax_treatment": "Section 47: Cost splits per NCLT scheme ratio",
        "formula_used": "DEMERGER_SUM_OF_PARTS",
        "gross_spread": float(arbitrage_gap),
        "market_price": float(current_price),
        "days_to_close": days_to_close,
        "scenario_breakdown": {
            "demerger_value": str(demerger_value),
            "parent_retained_value": str(parent_retained),
            "sum_of_parts": str(sum_of_parts),
            "estimated_listing_price_used": str(estimated_listing_price.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
            "price_source": price_source
        }
    }

FORMULA_MAP = {
    "BUYBACK": calculate_buyback,
    "OPEN_OFFER": calculate_open_offer,
    "MERGER_SCHEME": calculate_scheme_swap,
    "RIGHTS_ISSUE": calculate_rights_issue,
    "DEMERGER": calculate_demerger,
}

if __name__ == "__main__":
    payload = os.environ.get("INPUT_PAYLOAD")
    if not payload:
        print(json.dumps({"error": "No INPUT_PAYLOAD provided"}), file=sys.stderr)
        sys.exit(1)
        
    try:
        data = json.loads(payload)
        formula_type = data.get("formula_type")
        params = data.get("params", {})
        
        handler = FORMULA_MAP.get(formula_type)
        if not handler:
            print(json.dumps({"error": "Unknown formula_type", "detail": formula_type}), file=sys.stderr)
            sys.exit(1)
            
        result = handler(params)
        print(json.dumps(result))
    except Exception as e:
        import traceback
        err_msg = traceback.format_exc()
        print(json.dumps({"error": "Calculation failed", "detail": str(e), "traceback": err_msg}), file=sys.stderr)
        sys.exit(1)
