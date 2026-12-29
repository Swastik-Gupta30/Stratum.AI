"""Tax on buybacks and on selling listed shares, by date.

Every rate and section here is listed with its source in LEGAL_SOURCES.md. A change in the law is a
new entry in one of the two lists, never an edit to an old one: old offers keep their old rules.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel

FINANCE_ACT_2024 = "https://egazette.gov.in/WriteReadData/2024/256436.pdf"
INCOME_TAX_ACT_2025 = (
    "https://www.incometaxindia.gov.in/documents/d/guest/"
    "income_tax_act_2025_as_amended_by_fa_act_2026-pdf"
)

ZERO = Decimal(0)
CESS_PERCENT = Decimal(4)

# SEBI's current tender-offer rules start here. Older offers followed other rules.
EARLIEST_SUPPORTED = date(2023, 3, 9)

OLD_SHARES_BEFORE = date(2018, 2, 1)
OLD_SHARES = (
    "Shares bought before February 2018 can have a higher cost for tax than the price paid. That "
    "rule isn't included, so the tax on a gain may be too high."
)


class Regime(BaseModel):
    """How the money received in a buyback is taxed for the shareholder."""

    id: Literal["exempt", "dividend", "capital_gains"]
    start: date
    end: date | None
    title: str
    summary: str
    reference: str
    url: str


class SaleRates(BaseModel):
    """Tax on gains from listed shares when securities transaction tax is paid."""

    start: date
    end: date | None
    short_term_percent: Decimal
    long_term_percent: Decimal
    long_term_exemption: Decimal
    reference: str
    url: str


REGIMES = [
    Regime(
        id="exempt",
        start=EARLIEST_SUPPORTED,
        end=date(2024, 9, 30),
        title="Tax-free for the shareholder",
        summary="The company pays the tax on the buyback. The shareholder pays none.",
        reference="Income-tax Act 1961, sections 115QA and 10(34A)",
        url=FINANCE_ACT_2024,
    ),
    Regime(
        id="dividend",
        start=date(2024, 10, 1),
        end=date(2026, 3, 31),
        title="Taxed as a dividend",
        summary=(
            "The whole amount received is taxed at the shareholder's slab rate. The purchase cost "
            "can't be deducted; it becomes a capital loss instead."
        ),
        reference="Income-tax Act 1961, sections 2(22)(f) and 46A",
        url=FINANCE_ACT_2024,
    ),
    Regime(
        id="capital_gains",
        start=date(2026, 4, 1),
        end=None,
        title="Taxed as capital gains",
        summary=(
            "Only the profit is taxed: the amount received minus the purchase cost. "
            "Promoters pay extra tax, which isn't included here."
        ),
        reference="Income-tax Act 2025, sections 69, 196 and 198",
        url=INCOME_TAX_ACT_2025,
    ),
]

SALE_RATES = [
    SaleRates(
        start=EARLIEST_SUPPORTED,
        end=date(2024, 3, 31),
        short_term_percent=Decimal(15),
        long_term_percent=Decimal(10),
        long_term_exemption=Decimal(100_000),
        reference="Income-tax Act 1961, sections 111A and 112A",
        url="https://www.indiabudget.gov.in/budget2024-25/doc/memo.pdf",
    ),
    # The exemption went up for all of 2024-25, the rates only from 23 July 2024.
    SaleRates(
        start=date(2024, 4, 1),
        end=date(2024, 7, 22),
        short_term_percent=Decimal(15),
        long_term_percent=Decimal(10),
        long_term_exemption=Decimal(125_000),
        reference="Income-tax Act 1961, sections 111A and 112A",
        url=FINANCE_ACT_2024,
    ),
    SaleRates(
        start=date(2024, 7, 23),
        end=date(2026, 3, 31),
        short_term_percent=Decimal(20),
        long_term_percent=Decimal("12.5"),
        long_term_exemption=Decimal(125_000),
        reference="Income-tax Act 1961, sections 111A and 112A",
        url=FINANCE_ACT_2024,
    ),
    SaleRates(
        start=date(2026, 4, 1),
        end=None,
        short_term_percent=Decimal(20),
        long_term_percent=Decimal("12.5"),
        long_term_exemption=Decimal(125_000),
        reference="Income-tax Act 2025, sections 196 and 198",
        url=INCOME_TAX_ACT_2025,
    ),
]


def in_force[Rule: (Regime, SaleRates)](rules: list[Rule], day: date) -> Rule:
    for rule in rules:
        if rule.start <= day and (rule.end is None or day <= rule.end):
            return rule
    raise ValueError(f"No tax rule covers {day}")


def paisa(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def is_long_term(bought: date, sold: date) -> bool:
    """Listed shares are long-term when held for more than twelve months."""
    try:
        twelve_months_on = bought.replace(year=bought.year + 1)
    except ValueError:  # bought on 29 February
        twelve_months_on = date(bought.year + 1, 2, 28)
    return sold > twelve_months_on


class Outcome(BaseModel):
    """What one choice (tendering or selling) leaves the investor with."""

    received: Decimal
    cost: Decimal
    exemption_used: Decimal
    taxable: Decimal
    rate_percent: Decimal
    income_tax: Decimal
    cess: Decimal
    total_tax: Decimal
    after_tax: Decimal
    # A loss the investor may set off against other capital gains. Not counted in `after_tax`.
    capital_loss: Decimal
    capital_loss_could_save: Decimal


def _outcome(
    received: Decimal,
    cost: Decimal,
    taxable: Decimal,
    rate_percent: Decimal,
    *,
    exemption_used: Decimal = ZERO,
    capital_loss: Decimal = ZERO,
    loss_rate_percent: Decimal = ZERO,
) -> Outcome:
    income_tax = paisa(taxable * rate_percent / 100)
    cess = paisa(income_tax * CESS_PERCENT / 100)
    saving = capital_loss * loss_rate_percent / 100 * (100 + CESS_PERCENT) / 100
    return Outcome(
        received=paisa(received),
        cost=paisa(cost),
        exemption_used=paisa(exemption_used),
        taxable=paisa(taxable),
        rate_percent=rate_percent,
        income_tax=income_tax,
        cess=cess,
        total_tax=income_tax + cess,
        after_tax=paisa(received) - income_tax - cess,
        capital_loss=paisa(capital_loss),
        capital_loss_could_save=paisa(saving),
    )


def sale_outcome(
    received: Decimal, cost: Decimal, day: date, *, long_term: bool, long_term_gains_used: Decimal
) -> Outcome:
    """Capital gains tax. `long_term_gains_used` has already used up part of the exemption."""
    rates = in_force(SALE_RATES, day)
    rate = rates.long_term_percent if long_term else rates.short_term_percent
    gain = received - cost
    if gain <= 0:
        return _outcome(received, cost, ZERO, rate, capital_loss=-gain, loss_rate_percent=rate)
    exemption = ZERO
    if long_term:
        exemption = min(gain, max(ZERO, rates.long_term_exemption - long_term_gains_used))
    return _outcome(received, cost, gain - exemption, rate, exemption_used=exemption)


def buyback_outcome(
    received: Decimal,
    cost: Decimal,
    day: date,
    *,
    long_term: bool,
    long_term_gains_used: Decimal,
    slab_percent: Decimal,
) -> Outcome:
    match in_force(REGIMES, day).id:
        case "exempt":
            return _outcome(received, cost, ZERO, ZERO)
        case "dividend":
            rates = in_force(SALE_RATES, day)
            return _outcome(
                received,
                cost,
                received,
                slab_percent,
                capital_loss=cost,
                loss_rate_percent=(
                    rates.long_term_percent if long_term else rates.short_term_percent
                ),
            )
        case "capital_gains":
            return sale_outcome(
                received, cost, day, long_term=long_term, long_term_gains_used=long_term_gains_used
            )
