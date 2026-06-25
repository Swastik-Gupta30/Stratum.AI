from decimal import Decimal, ROUND_HALF_UP
from src.calculators.base_calculator import BaseCalculator, CalculationResult

class RightsIssueArbitrageCalculator(BaseCalculator):
    def validate_params(self, params: dict) -> bool:
        required = ["current_market_price", "issue_price", "rights_entitlement_ratio", "days_to_close"]
        return all(k in params for k in required)

    def calculate(self, params: dict) -> CalculationResult:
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
        
        return CalculationResult(
            gross_yield_percent=gross_yield,
            net_yield_percent=net_yield,
            implied_value=terp,
            market_price=market_price,
            gross_spread=rights_value,
            annualized_yield_percent=annualized,
            days_to_close=days_to_close,
            tax_treatment="LTCG 12.5% on rights entitlement gains",
            formula_used="TERP_RIGHTS_ISSUE",
            scenario_breakdown={
                "terp": str(terp),
                "rights_value_per_share": str(rights_value),
                "issue_price": str(issue_price.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
                "profitable_to_subscribe": bool(issue_price < terp)
            }
        )
