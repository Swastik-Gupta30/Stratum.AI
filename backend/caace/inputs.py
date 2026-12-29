"""Number formats and checks that the inputs of every calculation share."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_FLOOR, Decimal
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, ValidationInfo

INDIA = timezone(timedelta(hours=5, minutes=30))


def _no_floats(value: Any) -> Any:
    if isinstance(value, float):
        raise ValueError('Send decimals as text, for example "1800.50".')
    return value


Number = Annotated[Decimal, BeforeValidator(_no_floats)]
Price = Annotated[Number, Field(gt=0, le=10_000_000, decimal_places=2)]
Percent = Annotated[Number, Field(ge=0, le=100, decimal_places=2)]
Shares = Annotated[int, Field(ge=1, le=1_000_000_000)]
# One side of a ratio such as 1.8 new shares for every 10 held.
Part = Annotated[Number, Field(gt=0, le=1_000_000_000)]


def today_in_india() -> date:
    return datetime.now(UTC).astimezone(INDIA).date()


def whole(shares: Decimal) -> int:
    """Fractions of a share are left out."""
    return int(shares.to_integral_value(ROUND_FLOOR))


def in_order(day: date | None, info: ValidationInfo, earlier: dict[str, str]) -> date | None:
    """Refuses a date before one of the `earlier` ones, which map a field to its name."""
    for field, name in earlier.items():
        before = info.data.get(field)
        if day and before and day < before:
            raise ValueError(f"This is before the {name}.")
    return day
