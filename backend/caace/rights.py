"""What a rights issue means for a shareholder: buy the new shares, sell the right, or do nothing.

All of it is worked out with the theoretical price after the rights issue. Tax isn't included.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from caace import rules
from caace.inputs import Part, Price, Shares, whole
from caace.tax import paisa


class RightsInput(BaseModel):
    # The issue
    offer_price: Price
    rights_buys: Part
    rights_per: Part
    record_date: date | None = None
    open_date: date | None = None
    renounce_date: date | None = None
    close_date: date | None = None

    # The investor
    shares_held: Shares
    market_price: Price  # with the right, so before the first day without it
    right_price: Price | None = None  # of one right on the stock exchange


class Choice(BaseModel):
    shares: int
    paid: Decimal
    received: Decimal
    worth: Decimal  # of the shares afterwards
    change: Decimal  # against the value of the holding before


class RightsResult(BaseModel):
    kind: Literal["rights"] = "rights"
    entitled_shares: int
    price_after: Decimal  # the theoretical ex-rights price
    right_worth: Decimal  # the theoretical value of the right to buy one new share
    worth_before: Decimal
    buy: Choice
    sell: Choice
    nothing: Choice
    warnings: list[str]
    checks: list[rules.Check]


def calculate(given: RightsInput, today: date) -> RightsResult:
    held, price, market = given.shares_held, given.offer_price, given.market_price
    new, per = given.rights_buys, given.rights_per
    entitled = whole(held * new / per)
    after = (per * market + new * price) / (per + new)
    right = max(after - price, Decimal(0))
    before = held * market

    def choice(shares: int, paid: Decimal, received: Decimal) -> Choice:
        worth = shares * after
        return Choice(
            shares=shares,
            paid=paisa(paid),
            received=paisa(received),
            worth=paisa(worth),
            change=paisa(worth + received - paid - before),
        )

    warnings = []
    if price >= market:
        warnings.append(
            "The issue price isn't below the market price, so the right has no value: the same "
            "shares cost no more in the market."
        )
    return RightsResult(
        entitled_shares=entitled,
        price_after=paisa(after),
        right_worth=paisa(right),
        worth_before=paisa(before),
        buy=choice(held + entitled, entitled * price, Decimal(0)),
        sell=choice(held, Decimal(0), entitled * (given.right_price or right)),
        nothing=choice(held, Decimal(0), Decimal(0)),
        warnings=warnings,
        checks=rules.check(
            "RIGHTS_ISSUE",
            rules.Offer(
                record_date=given.record_date,
                open_date=given.open_date,
                renounce_date=given.renounce_date,
                close_date=given.close_date,
            ),
        ),
    )
