from decimal import Decimal, ROUND_HALF_UP
from src.calculators.base_calculator import BaseCalculator, CalculationResult
from src.tools.ratio_parser import parse_ratio

class BuybackYieldCalculator(BaseCalculator):
    def validate_params(self, params: dict) -> bool:
        required = ["buyback_price", "current_market_price", "acceptance_ratio_estimate", "days_to_close"]
        return all(k in params for k in required)

    def calculate(self, params: dict) -> CalculationResult:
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
            
        # ROUND_HALF_UP to 4 places
        gross_yield = gross_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
        net_yield = net_yield.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
        if annualized is not None:
            annualized = annualized.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
        blended_value = blended_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)
        
        return CalculationResult(
            gross_yield_percent=gross_yield,
            net_yield_percent=net_yield,
            implied_value=blended_value,
            market_price=market_price,
            gross_spread=(blended_value - market_price).quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP),
            annualized_yield_percent=annualized,
            days_to_close=days_to_close,
            tax_treatment="Section 115QA: Zero tax at shareholder level",
            formula_used="BLENDED_VALUE_BUYBACK",
            scenario_breakdown={
                "accepted_portion": str(accepted_payout.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
                "unaccepted_portion": str(unaccepted_value.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
                "acceptance_ratio_used": str(acceptance_ratio.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP))
            }
        )
