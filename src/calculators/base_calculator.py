from abc import ABC, abstractmethod
from decimal import Decimal
from dataclasses import dataclass

@dataclass
class CalculationResult:
    gross_yield_percent: Decimal
    net_yield_percent: Decimal
    implied_value: Decimal
    market_price: Decimal
    gross_spread: Decimal
    annualized_yield_percent: Decimal | None
    days_to_close: int | None
    tax_treatment: str
    formula_used: str
    scenario_breakdown: dict

class BaseCalculator(ABC):
    @abstractmethod
    def calculate(self, params: dict) -> CalculationResult:
        pass

    @abstractmethod
    def validate_params(self, params: dict) -> bool:
        pass
