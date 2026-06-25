import pytest
import os
import json
from decimal import Decimal
from src.tools.ratio_parser import parse_ratio
from src.calculators.buyback_calculator import BuybackYieldCalculator
from src.calculators.open_offer_calculator import OpenOfferYieldCalculator, SEBI_OPEN_OFFER_MINIMUM
from src.calculators.scheme_swap_calculator import SchemeSwapCalculator
from src.calculators.rights_issue_calculator import RightsIssueArbitrageCalculator
from src.calculators.demerger_calculator import DemergerSumOfPartsCalculator
from src.graph.agent_nodes.modeler_node import _compute_days_to_close, _clean_params, quantitative_modeler_node
from src.graph.state_definitions import CorporateActionState
import datetime

# --- RATIO PARSER TESTS ---

def test_ratio_parser_standard():
    assert parse_ratio("15:1") == Decimal("15") / Decimal("16")

def test_ratio_parser_equal():
    assert parse_ratio("1:1") == Decimal("0.5")

def test_ratio_parser_minority():
    assert parse_ratio("3:7") == Decimal("3") / Decimal("10")

def test_ratio_parser_bad_input():
    with pytest.raises(ValueError):
        parse_ratio("bad_input")

def test_ratio_parser_missing_colon():
    with pytest.raises(ValueError):
        parse_ratio("15")

# --- BUYBACK CALCULATOR TESTS ---

def test_buyback_known_values():
    calc = BuybackYieldCalculator()
    params = {
        "buyback_price": "3150",
        "current_market_price": "2890.50",
        "acceptance_ratio_estimate": "0.64",
        "days_to_close": 21
    }
    res = calc.calculate(params)
    assert res.gross_yield_percent == Decimal("5.7457")
    assert res.net_yield_percent == res.gross_yield_percent
    assert "115QA" in res.tax_treatment

def test_buyback_entitlement_ratio_overrides_acceptance():
    calc = BuybackYieldCalculator()
    params = {
        "buyback_price": "3150",
        "current_market_price": "2890.50",
        "acceptance_ratio_estimate": "0.50",
        "entitlement_ratio_small": "15:1",
        "days_to_close": 21
    }
    res = calc.calculate(params)
    assert res.scenario_breakdown["acceptance_ratio_used"] == str(Decimal("0.9375").quantize(Decimal("0.0000")))

def test_buyback_validate_params():
    calc = BuybackYieldCalculator()
    params = {
        "buyback_price": "3150",
        "current_market_price": "2890.50",
        "acceptance_ratio_estimate": "0.50",
        "days_to_close": 21
    }
    assert calc.validate_params(params) is True
    
    del params["days_to_close"]
    assert calc.validate_params(params) is False

# --- OPEN OFFER CALCULATOR TESTS ---

def test_open_offer_known_values():
    calc = OpenOfferYieldCalculator()
    params = {
        "offer_price": "500",
        "current_market_price": "450",
        "days_to_close": 30
    }
    res = calc.calculate(params)
    assert res.gross_yield_percent == Decimal("2.8889")
    assert res.net_yield_percent < res.gross_yield_percent

def test_open_offer_sebi_minimum_hardcoded():
    assert SEBI_OPEN_OFFER_MINIMUM == Decimal("0.26")

# --- SCHEME SWAP TESTS ---

def test_scheme_swap_shares_no_tax():
    calc = SchemeSwapCalculator()
    params = {
        "swap_ratio": "0.3",
        "acquirer_current_price": "1000",
        "target_current_price": "280",
        "days_to_close": 60,
        "consideration_type": "SHARES"
    }
    res = calc.calculate(params)
    assert res.gross_yield_percent == Decimal("7.1429")
    assert res.net_yield_percent == res.gross_yield_percent

def test_scheme_swap_cash_taxed():
    calc = SchemeSwapCalculator()
    params = {
        "swap_ratio": "0.3",
        "acquirer_current_price": "1000",
        "target_current_price": "280",
        "days_to_close": 60,
        "consideration_type": "CASH"
    }
    res = calc.calculate(params)
    assert res.net_yield_percent < res.gross_yield_percent

# --- RIGHTS ISSUE TESTS ---

def test_rights_issue_terp_formula():
    calc = RightsIssueArbitrageCalculator()
    params = {
        "current_market_price": "100",
        "issue_price": "80",
        "rights_entitlement_ratio": "1:2",
        "days_to_close": 30
    }
    res = calc.calculate(params)
    assert res.gross_yield_percent == Decimal("6.6667")

# --- DEMERGER TESTS ---

def test_demerger_book_value_baseline():
    calc = DemergerSumOfPartsCalculator()
    params = {
        "current_market_price": "1000",
        "swap_ratio": "0.5",
        "book_value_per_share": "200",
        "days_to_close": 45
    }
    res = calc.calculate(params)
    assert res.gross_spread == Decimal("0.0000")
    assert res.scenario_breakdown["price_source"] == "book_value_estimate"

def test_demerger_grey_market_overrides_book():
    calc = DemergerSumOfPartsCalculator()
    params = {
        "current_market_price": "1000",
        "swap_ratio": "0.5",
        "book_value_per_share": "200",
        "grey_market_price": "400",
        "days_to_close": 45
    }
    res = calc.calculate(params)
    assert res.scenario_breakdown["price_source"] == "grey_market"

# --- HELPER FUNCTION TESTS ---

def test_days_to_close_buyback():
    future_date = datetime.date.today() + datetime.timedelta(days=25)
    extracted = {"tender_close_date": {"extracted_value": future_date.strftime("%Y-%m-%d")}}
    assert _compute_days_to_close(extracted, "BUYBACK") == 25

def test_days_to_close_missing_returns_none():
    assert _compute_days_to_close({}, "BUYBACK") is None

def test_days_to_close_bad_date_returns_none():
    extracted = {"tender_close_date": {"extracted_value": "not-a-date"}}
    assert _compute_days_to_close(extracted, "BUYBACK") is None

def test_clean_params_strips_currency():
    params = {"buyback_price": "₹3,150.00", "days": 21}
    cleaned = _clean_params(params)
    assert cleaned["buyback_price"] == "3150.00"
    assert cleaned["days"] == 21

def test_clean_params_removes_none():
    params = {"a": "100", "b": None}
    cleaned = _clean_params(params)
    assert "b" not in cleaned

# --- MODELER NODE INTEGRATION TEST ---

def docker_available():
    import subprocess
    try:
        res = subprocess.run(["docker", "info"], capture_output=True, text=True)
        return res.returncode == 0
    except Exception:
        return False

@pytest.mark.asyncio
@pytest.mark.skipif(not docker_available(), reason="Docker not running")
async def test_modeler_node_buyback_end_to_end():
    future_date = datetime.date.today() + datetime.timedelta(days=21)
    
    state = CorporateActionState(
        event_id="test_001",
        event_type="BUYBACK",
        ticker="RELIANCE",
        current_market_price="2890.50",
        raw_markdown="",
        extracted_variables={
            "buyback_price": {"extracted_value": "3150.00", "extraction_status": "FOUND"},
            "acceptance_ratio_estimate": {"extracted_value": "0.64", "extraction_status": "FOUND"},
            "tender_close_date": {"extracted_value": future_date.strftime("%Y-%m-%d"), "extraction_status": "FOUND"}
        },
        math_results={},
        compliance_flags=[],
        iteration_count=1,
        routing_destination="modeler",
        critical_error=False,
        human_review_notes="",
        correction_history=[]
    )
    
    result = await quantitative_modeler_node(state)
    
    assert result["math_results"]["status"] == "SUCCESS"
    assert result["math_results"]["gross_yield_percent"] > 0
    assert result["routing_destination"] == "auditor"
    assert result["critical_error"] is False
