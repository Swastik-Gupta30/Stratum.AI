from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

import pytest

from caace import tax
from caace.buyback import BuybackInput, calculate

# Infosys 2025, from its letter of offer dated 18 November 2025. The investor is made up.
INFOSYS = {
    "offer_price": "1800",
    "small_buys": 2,
    "small_per": 11,
    "general_buys": 17,
    "general_per": 706,
    "record_price": "1502.80",
    "record_date": "2025-11-14",
    "letter_date": "2025-11-18",
    "open_date": "2025-11-20",
    "close_date": "2025-11-26",
    "payment_date": "2025-12-03",
    "size_percent": "24.31",
    "shares_held": 100,
    "purchase_price": "1500",
    "purchase_date": "2025-06-02",
    "slab_percent": "30",
    "long_term_gains_used": "0",
    "market_price": "1600",
    "extra_accepted_percent": "0",
}
ONLY_CHECKS = ["record_date", "letter_date", "open_date", "close_date", "size_percent"]
AFTER = date(2026, 12, 28)


def run(today=AFTER, **changes):
    return calculate(BuybackInput.model_validate(INFOSYS | changes), today)


def paid_on(day, bought="2023-03-01", **changes):
    """The same offer without its other dates, so only the payment date matters."""
    blank = dict.fromkeys(ONLY_CHECKS)
    return run(**blank | {"payment_date": day, "purchase_date": bought} | changes)


def results(result):
    return {check.id.removeprefix("BUYBACK-"): check.result for check in result.checks}


def test_infosys():
    small = run(shares_held=133)
    general = run(shares_held=134)  # 134 x 1502.80 is just over 2 lakh rupees
    assert (small.category, small.entitlement_percent) == ("small", Decimal("18.18"))
    assert (general.category, general.entitlement_percent) == ("general", Decimal("2.41"))
    assert small.entitled_shares == 24
    assert general.entitled_shares == 3
    assert set(results(small).values()) == {"pass"}
    assert small.regime.id == "dividend"
    assert small.warnings == []


@pytest.mark.parametrize(
    ("day", "bought", "expected_tax"),
    [
        ("2024-09-30", "2024-03-01", "0"),
        ("2024-10-01", "2024-03-01", "10108.80"),
        ("2026-03-31", "2025-10-01", "10108.80"),
        ("2026-04-01", "2025-10-01", "1123.20"),
    ],
)
def test_hand_worked_example_on_both_sides_of_each_change(day, bought, expected_tax):
    result = paid_on(day, bought)
    assert result.accepted_shares == 18
    assert result.tender.received == Decimal("32400")
    assert result.tender.total_tax == Decimal(expected_tax)
    assert result.tender.after_tax == Decimal("32400") - Decimal(expected_tax)


def test_comparison_with_selling():
    result = run()
    # Selling 18 at 1600: gain 1800, 20% is 360, cess 14.40
    assert result.sell.total_tax == Decimal("374.40")
    assert result.gain_before_tax == Decimal("3600")
    assert result.gain_after_tax == Decimal("22291.20") - Decimal("28425.60")
    assert result.gain_percent_of_holding == Decimal("-3.83")  # -6134.40 of 1,60,000
    # The cost of 27,000 becomes a loss worth up to 20.8% of itself.
    assert result.tender.capital_loss == Decimal("27000")
    assert result.tender.capital_loss_could_save == Decimal("5616")
    assert result.sell.capital_loss == 0


@pytest.mark.parametrize(
    ("day", "short", "long", "exemption"),
    [
        ("2024-03-31", "15", "10", "100000"),
        ("2024-04-01", "15", "10", "125000"),
        ("2024-07-22", "15", "10", "125000"),
        ("2024-07-23", "20", "12.5", "125000"),
        ("2026-03-31", "20", "12.5", "125000"),
        ("2026-04-01", "20", "12.5", "125000"),
    ],
)
def test_sale_rates_on_both_sides_of_each_change(day, short, long, exemption):
    # Selling 1,000 of 1,000 shares with a gain of 200 each: 2,00,000
    whole = {"shares_held": 1000, "purchase_price": "1400", "extra_accepted_percent": "100"}
    recent = (date.fromisoformat(day) - timedelta(30)).isoformat()
    short_term, long_term = paid_on(day, recent, **whole), paid_on(day, "2020-01-01", **whole)
    assert (short_term.long_term, long_term.long_term) == (False, True)
    assert short_term.sell.income_tax == Decimal(200_000) * Decimal(short) / 100
    taxed = 200_000 - Decimal(exemption)
    assert long_term.sell.taxable == taxed
    assert long_term.sell.income_tax == taxed * Decimal(long) / 100


def test_every_day_has_exactly_one_rule():
    for rules in (tax.REGIMES, tax.SALE_RATES):
        assert rules[0].start == tax.EARLIEST_SUPPORTED
        assert rules[-1].end is None
        for earlier, later in pairwise(rules):
            assert earlier.end + timedelta(1) == later.start


@pytest.mark.parametrize(
    ("bought", "sold", "long_term"),
    [
        ("2025-04-10", "2026-04-09", False),
        ("2025-04-10", "2026-04-10", False),  # exactly twelve months isn't "more than"
        ("2025-04-10", "2026-04-11", True),
        ("2024-02-29", "2025-02-28", False),
        ("2024-02-29", "2025-03-01", True),
    ],
)
def test_long_term_means_more_than_twelve_months(bought, sold, long_term):
    assert tax.is_long_term(date.fromisoformat(bought), date.fromisoformat(sold)) is long_term


@pytest.mark.parametrize(
    ("already_used", "exempt", "expected_tax"),
    [
        ("0", "5400", "0"),
        ("119600", "5400", "0"),
        ("119601", "5399", "0.14"),  # 1 rupee at 12.5% is 0.13 rounded up, cess 0.01
        ("125000", "0", "702.00"),
        ("999999", "0", "702.00"),
    ],
)
def test_long_term_exemption_is_shared_with_other_gains(already_used, exempt, expected_tax):
    result = paid_on("2026-06-01", long_term_gains_used=already_used)
    assert result.tender.exemption_used == Decimal(exempt)
    assert result.tender.total_tax == Decimal(expected_tax)


def test_selling_at_a_loss_or_at_cost_costs_no_tax():
    loss = paid_on("2026-06-01", purchase_price="2000")
    assert (loss.tender.total_tax, loss.tender.capital_loss) == (0, Decimal("3600"))
    assert loss.tender.capital_loss_could_save == Decimal("468")  # long-term: 13%
    even = paid_on("2026-06-01", purchase_price="1800")
    assert (even.tender.total_tax, even.tender.capital_loss) == (0, 0)


def test_zeros_are_real_values():
    free = run(purchase_price="0", slab_percent="0")  # bonus shares, income below the limit
    assert free.tender.total_tax == 0
    assert free.tender.capital_loss == 0
    nothing = run(shares_held=5)  # 5 x 2/11 is less than one share
    assert (nothing.entitled_shares, nothing.accepted_shares) == (0, 0)
    assert nothing.gain_after_tax == 0
    assert run(shares_held=6).entitled_shares == 1


def test_extra_shares_are_rounded_down():
    result = run(extra_accepted_percent="50.99")  # 82 x 50.99% is 41.8
    assert (result.entitled_shares, result.extra_accepted_shares) == (18, 41)
    assert (result.accepted_shares, result.returned_shares) == (59, 41)
    assert run(extra_accepted_percent="100").returned_shares == 0


@pytest.mark.parametrize(
    ("first", "last", "warned"),
    [
        ("2024-09-30", "2024-10-01", True),
        ("2024-10-01", "2024-10-10", False),
        ("2026-03-31", "2026-04-01", True),
        ("2026-04-01", "2026-04-13", False),
        ("2026-03-20", "2026-03-31", False),
    ],
)
def test_warns_when_an_offer_straddles_a_tax_change(first, last, warned):
    result = paid_on(last, record_date=first)
    assert bool(result.warnings) is warned
    if warned:
        assert "changed on" in result.warnings[0]


def test_warns_about_shares_from_before_february_2018():
    assert paid_on("2026-06-01", "2018-02-01").warnings == []
    assert "February 2018" in paid_on("2026-06-01", "2018-01-31").warnings[0]


def test_annualised_return_only_while_the_offer_is_open():
    last_day = run(today=date(2025, 11, 26))
    # -3.834% over 7 days, times 365/7
    assert last_day.annualised_percent == Decimal("-199.92")
    closed = run(today=date(2025, 11, 27))
    assert closed.annualised_percent is None
    assert "closed" in closed.annualised_note
    assert "missing" in paid_on("2026-06-01").annualised_note
    same_day = run(today=date(2025, 12, 3), close_date="2025-12-03")
    assert same_day.annualised_percent is None
