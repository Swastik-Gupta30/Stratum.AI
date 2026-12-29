"""Compares tendering shares in an open offer with selling the same shares in the market."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from caace import rules, tax
from caace.inputs import Number, Percent, Price, Shares, in_order, whole
from caace.tax import Outcome, SaleRates, paisa


class OpenOfferInput(BaseModel):
    """Order matters: each validator can only see the fields above its own."""

    # The offer
    offer_price: Price
    size_percent: Percent | None = None
    negotiated_price: Price | None = None
    average_price: Price | None = None
    identified_date: date | None = None
    letter_date: date | None = None
    open_date: date | None = None
    close_date: date | None = None
    payment_date: date

    # The investor
    shares_held: Shares
    purchase_price: Annotated[Number, Field(ge=0, le=10_000_000, decimal_places=4)]
    purchase_date: date
    long_term_gains_used: Annotated[Number, Field(ge=0, le=10**12, decimal_places=2)]
    market_price: Price
    accepted_percent: Percent

    @field_validator("close_date", "payment_date")
    @classmethod
    def dates_in_order(cls, day: date | None, info: ValidationInfo) -> date | None:
        earlier = {"open_date": "opening date"}
        if info.field_name == "payment_date":
            earlier["close_date"] = "closing date"
        return in_order(day, info, earlier)

    @field_validator("payment_date")
    @classmethod
    def supported(cls, day: date) -> date:
        if day < tax.EARLIEST_SUPPORTED:
            raise ValueError("CAACE doesn't have the tax rules from before 9 March 2023.")
        return day

    @field_validator("purchase_date")
    @classmethod
    def bought_in_time(cls, day: date, info: ValidationInfo) -> date:
        last = info.data.get("close_date") or info.data.get("payment_date")
        if last and day > last:
            raise ValueError("This is after the offer.")
        return day


class OpenOfferResult(BaseModel):
    kind: Literal["open_offer"] = "open_offer"
    accepted_shares: int
    returned_shares: int
    long_term: bool

    sale_rates: SaleRates
    tender: Outcome
    sell: Outcome

    gain_before_tax: Decimal
    gain_after_tax: Decimal
    gain_percent_of_holding: Decimal

    warnings: list[str]
    checks: list[rules.Check]


def calculate(given: OpenOfferInput, today: date) -> OpenOfferResult:
    held = given.shares_held
    accepted = whole(held * given.accepted_percent / 100)
    day = given.payment_date
    long_term = tax.is_long_term(given.purchase_date, day)

    # Shares are tendered through the stock exchange, so both are taxed like a sale there.
    def after_tax(price: Decimal) -> Outcome:
        return tax.sale_outcome(
            accepted * price,
            accepted * given.purchase_price,
            day,
            long_term=long_term,
            long_term_gains_used=given.long_term_gains_used,
        )

    tender, sell = after_tax(given.offer_price), after_tax(given.market_price)
    gain = tender.after_tax - sell.after_tax
    return OpenOfferResult(
        accepted_shares=accepted,
        returned_shares=held - accepted,
        long_term=long_term,
        sale_rates=tax.in_force(tax.SALE_RATES, day),
        tender=tender,
        sell=sell,
        gain_before_tax=tender.received - sell.received,
        gain_after_tax=gain,
        gain_percent_of_holding=paisa(gain / (held * given.market_price) * 100),
        warnings=[tax.OLD_SHARES]
        if long_term and given.purchase_date < tax.OLD_SHARES_BEFORE
        else [],
        checks=rules.check(
            "OPEN_OFFER",
            rules.Offer(
                offer_price=given.offer_price,
                size_percent=given.size_percent,
                negotiated_price=given.negotiated_price,
                average_price=given.average_price,
                identified_date=given.identified_date,
                letter_date=given.letter_date,
                open_date=given.open_date,
                close_date=given.close_date,
                payment_date=day,
            ),
        ),
    )
