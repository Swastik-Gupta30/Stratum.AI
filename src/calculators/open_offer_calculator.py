from decimal import Decimal, ROUND_HALF_UP
from src.calculators.base_calculator import BaseCalculator, CalculationResult

SEBI_OPEN_OFFER_MINIMUM = Decimal("0.26")
LTCG_RATE = Decimal("0.125")

class OpenOfferYieldCalculator(BaseCalculator):
    def validate_params(self, params: dict) -> bool:
        required = ["offer_price", "current_market_price", "days_to_close"]
        return all(k in params for k in required)

    def calculate(self, params: dict) -> CalculationResult:
        offer_price = Decimal(params["offer_price"])
        market_price = Decimal(params["current_market_price"])
        days_to_close = int(params["days_to_close"])
        
        entitlement = SEBI_OPEN_OFFER_MINIMUM
        blended = (offer_price * entitlement) + (market_price * (Decimal("1") - entitlement))
        
        gross_yield = ((blended - market_price) / market_price) * Decimal("100")
        gain_per_share = blended - market_price
        
        if gain_per_share > 0:
            tax_per_share = gain_per_share * LTCG_RATE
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
        
        return CalculationResult(
            gross_yield_percent=gross_yield,
            net_yield_percent=net_yield,
            implied_value=blended,
            market_price=market_price,
            gross_spread=gain_per_share.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP),
            annualized_yield_percent=annualized,
            days_to_close=days_to_close,
            tax_treatment="LTCG 12.5% on gains above ₹1.25L exemption",
            formula_used="SEBI_OPEN_OFFER_BLENDED",
            scenario_breakdown={
                "tax_per_share_estimated": str(tax_per_share.quantize(Decimal('0.0000'), rounding=ROUND_HALF_UP))
            }
        )
