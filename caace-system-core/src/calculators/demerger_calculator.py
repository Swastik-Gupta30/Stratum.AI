from decimal import Decimal, ROUND_HALF_UP
from src.calculators.base_calculator import BaseCalculator, CalculationResult

class DemergerSumOfPartsCalculator(BaseCalculator):
    def validate_params(self, params: dict) -> bool:
        required = ["current_market_price", "swap_ratio", "book_value_per_share", "days_to_close"]
        return all(k in params for k in required)

    def calculate(self, params: dict) -> CalculationResult:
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
        
        return CalculationResult(
            gross_yield_percent=gross_yield,
            net_yield_percent=net_yield,
            implied_value=sum_of_parts,
            market_price=current_price,
            gross_spread=arbitrage_gap,
            annualized_yield_percent=annualized,
            days_to_close=days_to_close,
            tax_treatment="Section 47: Cost splits per NCLT scheme ratio",
            formula_used="DEMERGER_SUM_OF_PARTS",
            scenario_breakdown={
                "demerger_value": str(demerger_value),
                "parent_retained_value": str(parent_retained),
                "sum_of_parts": str(sum_of_parts),
                "estimated_listing_price_used": str(estimated_listing_price.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP)),
                "price_source": price_source
            }
        )
