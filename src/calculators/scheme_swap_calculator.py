from decimal import Decimal, ROUND_HALF_UP
from src.calculators.base_calculator import BaseCalculator, CalculationResult

class SchemeSwapCalculator(BaseCalculator):
    def validate_params(self, params: dict) -> bool:
        required = ["swap_ratio", "acquirer_current_price", "target_current_price", "days_to_close"]
        return all(k in params for k in required)

    def calculate(self, params: dict) -> CalculationResult:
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
        
        return CalculationResult(
            gross_yield_percent=gross_yield,
            net_yield_percent=net_yield,
            implied_value=implied_value,
            market_price=target_price,
            gross_spread=gross_spread,
            annualized_yield_percent=annualized,
            days_to_close=days_to_close,
            tax_treatment=tax_note,
            formula_used="SCHEME_SWAP_IMPLIED_VALUE",
            scenario_breakdown={
                "cash_component": str(cash_component.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
                "consideration_type": consideration_type
            }
        )
