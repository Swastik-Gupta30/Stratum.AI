"""The new shares a shareholder gets in a merger or a demerger."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from caace import rules
from caace.inputs import Part, Price, Shares, whole
from caace.tax import paisa


class DemergerInput(BaseModel):
    share_buys: Part
    share_per: Part
    shares_held: Shares


class MergerInput(DemergerInput):
    """The filing has no market prices, so a person enters them. Without them there is no value."""

    market_price: Price | None = None  # of the company that is absorbed
    new_price: Price | None = None  # of the company that takes over


class SwapResult(BaseModel):
    kind: Literal["swap"] = "swap"
    new_shares: int
    fraction: Decimal  # the part of a share that is left over
    worth_before: Decimal | None
    worth_after: Decimal | None  # with the left-over part
    change: Decimal | None
    change_percent: Decimal | None
    note: str
    warnings: list[str]
    checks: list[rules.Check]


def merger(given: MergerInput, today: date) -> SwapResult:
    shares = given.shares_held * given.share_buys / given.share_per
    before = given.market_price and given.shares_held * given.market_price
    after = given.new_price and shares * given.new_price
    change = after - before if before and after else None
    return _result(
        shares,
        "Enter both market prices to see what the exchange is worth."
        if change is None
        else "At the market prices you entered. They change every day until the merger happens.",
        worth_before=paisa(before) if before else None,
        worth_after=paisa(after) if after else None,
        change=None if change is None else paisa(change),
        change_percent=paisa(change / before * 100) if before and change is not None else None,
    )


def demerger(given: DemergerInput, today: date) -> SwapResult:
    return _result(
        given.shares_held * given.share_buys / given.share_per,
        "You keep your old shares. What the new ones are worth can't be worked out: they have no "
        "market price until they are listed, and the price of the old ones falls by an unknown "
        "part.",
    )


def _result(shares: Decimal, note: str, **values: Decimal | None) -> SwapResult:
    new = whole(shares)
    return SwapResult(
        new_shares=new,
        fraction=(shares - new).quantize(Decimal("0.0001")),
        worth_before=values.get("worth_before"),
        worth_after=values.get("worth_after"),
        change=values.get("change"),
        change_percent=values.get("change_percent"),
        note=note,
        warnings=[],
        checks=[],  # CAACE has no SEBI checks for schemes, and the site says so
    )
