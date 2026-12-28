"""Compares tendering shares in a buyback with selling the same shares in the market."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_FLOOR, Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, ValidationInfo, field_validator

from caace import rules, tax
from caace.tax import Outcome, Regime, SaleRates, paisa

SMALL_SHAREHOLDER_LIMIT = Decimal(200_000)  # regulation 2(1)(n)
INDIA = timezone(timedelta(hours=5, minutes=30))


def _no_floats(value: Any) -> Any:
    if isinstance(value, float):
        raise ValueError('Send decimals as text, for example "1800.50".')
    return value


Number = Annotated[Decimal, BeforeValidator(_no_floats)]
Price = Annotated[Number, Field(gt=0, le=10_000_000, decimal_places=2)]
Percent = Annotated[Number, Field(ge=0, le=100, decimal_places=2)]
Shares = Annotated[int, Field(ge=1, le=1_000_000_000)]


class BuybackInput(BaseModel):
    """Order matters: each validator can only see the fields above its own."""

    # The offer
    offer_price: Price
    small_buys: Shares
    small_per: Shares
    general_buys: Shares
    general_per: Shares
    record_price: Price

    # Its dates. Only the payment date changes the money; the others are for the SEBI checks.
    record_date: date | None = None
    letter_date: date | None = None
    open_date: date | None = None
    close_date: date | None = None
    payment_date: date
    size_percent: Percent | None = None

    # The investor
    shares_held: Shares
    purchase_price: Annotated[Number, Field(ge=0, le=10_000_000, decimal_places=4)]
    purchase_date: date
    slab_percent: Annotated[Number, Field(ge=0, le=30, decimal_places=2)]
    long_term_gains_used: Annotated[Number, Field(ge=0, le=10**12, decimal_places=2)]
    market_price: Price
    extra_accepted_percent: Percent

    @field_validator("small_per", "general_per")
    @classmethod
    def ratio_is_at_most_one(cls, per: int, info: ValidationInfo) -> int:
        buys = info.data.get(str(info.field_name).replace("_per", "_buys"))
        if buys is not None and buys > per:
            raise ValueError("The company can't buy more shares than are held.")
        return per

    @field_validator("letter_date", "open_date", "close_date", "payment_date")
    @classmethod
    def dates_in_order(cls, day: date | None, info: ValidationInfo) -> date | None:
        earlier = {
            "letter_date": {"record_date": "record date"},
            "open_date": {"record_date": "record date"},
            "close_date": {"record_date": "record date", "open_date": "opening date"},
            "payment_date": {
                "record_date": "record date",
                "open_date": "opening date",
                "close_date": "closing date",
            },
        }
        for field, name in earlier[str(info.field_name)].items():
            before = info.data.get(field)
            if day and before and day < before:
                raise ValueError(f"This is before the {name}.")
        return day

    @field_validator("payment_date")
    @classmethod
    def supported(cls, day: date) -> date:
        if day < tax.EARLIEST_SUPPORTED:
            raise ValueError("Buybacks paid before 9 March 2023 followed other rules.")
        return day

    @field_validator("purchase_date")
    @classmethod
    def held_on_record_date(cls, day: date, info: ValidationInfo) -> date:
        record, payment = info.data.get("record_date"), info.data.get("payment_date")
        if record and day >= record:
            raise ValueError("Only shares bought before the record date can be tendered.")
        if payment and day > payment:
            raise ValueError("This is after the payment date.")
        return day


class BuybackResult(BaseModel):
    category: Literal["small", "general"]
    holding_value_on_record_date: Decimal
    entitlement_percent: Decimal
    entitled_shares: int
    extra_accepted_shares: int
    accepted_shares: int
    returned_shares: int
    long_term: bool

    regime: Regime
    sale_rates: SaleRates
    tender: Outcome
    sell: Outcome

    gain_before_tax: Decimal
    gain_after_tax: Decimal
    gain_percent_of_holding: Decimal
    annualised_percent: Decimal | None
    annualised_note: str

    warnings: list[str]
    checks: list[rules.Check]


def today_in_india() -> date:
    return datetime.now(UTC).astimezone(INDIA).date()


def _whole(shares: Decimal) -> int:
    return int(shares.to_integral_value(ROUND_FLOOR))


def _straddle_warnings(given: BuybackInput, regime: Regime) -> list[str]:
    days = [given.record_date, given.letter_date, given.open_date, given.close_date]
    first = min(day for day in [*days, given.payment_date] if day)
    if first >= regime.start:
        return []
    before = tax.in_force(tax.REGIMES, max(first, tax.EARLIEST_SUPPORTED))
    if before.id == regime.id:
        return []
    return [
        f"The tax rules changed on {regime.start:%d %B %Y}, in the middle of this offer. This uses "
        f'the rules on the payment date: "{regime.title}". Before the change it was '
        f'"{before.title}". Confirm which one applies before you decide.'
    ]


def _annualised(given: BuybackInput, percent: Decimal, today: date) -> tuple[Decimal | None, str]:
    if given.close_date is None:
        return None, "Not shown: the closing date is missing."
    if given.close_date < today:
        return None, "Not shown: this offer has closed."
    days = (given.payment_date - today).days
    if days < 1:
        return None, "Not shown: the payment is due today."
    note = f"Simple rate over the {days} day{'' if days == 1 else 's'} until payment."
    return paisa(percent * 365 / days), note


def calculate(given: BuybackInput, today: date) -> BuybackResult:
    held = given.shares_held
    value_on_record_date = held * given.record_price
    small = value_on_record_date <= SMALL_SHAREHOLDER_LIMIT
    buys, per = (
        (given.small_buys, given.small_per) if small else (given.general_buys, given.general_per)
    )
    entitled = held * buys // per  # fractions of a share are ignored
    extra = _whole((held - entitled) * given.extra_accepted_percent / 100)
    accepted = entitled + extra

    day = given.payment_date
    long_term = tax.is_long_term(given.purchase_date, day)
    cost = accepted * given.purchase_price
    regime = tax.in_force(tax.REGIMES, day)
    tender = tax.buyback_outcome(
        accepted * given.offer_price,
        cost,
        day,
        long_term=long_term,
        long_term_gains_used=given.long_term_gains_used,
        slab_percent=given.slab_percent,
    )
    sell = tax.sale_outcome(
        accepted * given.market_price,
        cost,
        day,
        long_term=long_term,
        long_term_gains_used=given.long_term_gains_used,
    )

    gain = tender.after_tax - sell.after_tax
    percent = gain / (held * given.market_price) * 100
    annualised, annualised_note = _annualised(given, percent, today)

    warnings = _straddle_warnings(given, regime)
    if long_term and given.purchase_date < date(2018, 2, 1):
        warnings.append(
            "Shares bought before February 2018 can have a higher cost for tax than the price "
            "paid. That rule isn't included, so the tax on a gain may be too high."
        )

    return BuybackResult(
        category="small" if small else "general",
        holding_value_on_record_date=paisa(value_on_record_date),
        entitlement_percent=paisa(Decimal(100) * buys / per),
        entitled_shares=entitled,
        extra_accepted_shares=extra,
        accepted_shares=accepted,
        returned_shares=held - accepted,
        long_term=long_term,
        regime=regime,
        sale_rates=tax.in_force(tax.SALE_RATES, day),
        tender=tender,
        sell=sell,
        gain_before_tax=tender.received - sell.received,
        gain_after_tax=gain,
        gain_percent_of_holding=paisa(percent),
        annualised_percent=annualised,
        annualised_note=annualised_note,
        warnings=warnings,
        checks=rules.check(
            rules.Offer(
                record_date=given.record_date,
                letter_date=given.letter_date,
                open_date=given.open_date,
                close_date=given.close_date,
                payment_date=day,
                size_percent=given.size_percent,
            )
        ),
    )
