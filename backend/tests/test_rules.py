from datetime import date
from decimal import Decimal

import pytest

from caace.rules import RULES, Offer, check
from caace.workdays import HOLIDAYS, NoCalendar, count_working_days, is_working_day

INFOSYS = {
    "record_date": date(2025, 11, 14),
    "letter_date": date(2025, 11, 18),
    "open_date": date(2025, 11, 20),
    "close_date": date(2025, 11, 26),
    "payment_date": date(2025, 12, 3),
    "size_percent": Decimal("24.31"),
}


def one(rule, **changes):
    found = {c.id: c for c in check("BUYBACK", Offer(**INFOSYS | changes))}
    return found[f"BUYBACK-{rule}"]


@pytest.mark.parametrize(
    ("rule", "changes", "result"),
    [
        # Friday 14 November is the record date, so Tuesday 18 is working day 2.
        ("LETTER", {"letter_date": date(2025, 11, 14)}, "pass"),
        ("LETTER", {"letter_date": date(2025, 11, 17)}, "pass"),
        ("LETTER", {"letter_date": date(2025, 11, 18)}, "pass"),
        ("LETTER", {"letter_date": date(2025, 11, 19)}, "fail"),
        ("OPENING", {"open_date": date(2025, 11, 19)}, "pass"),
        ("OPENING", {"open_date": date(2025, 11, 20)}, "pass"),
        ("OPENING", {"open_date": date(2025, 11, 21)}, "fail"),
        ("WINDOW", {"close_date": date(2025, 11, 25)}, "fail"),
        ("WINDOW", {"close_date": date(2025, 11, 26)}, "pass"),
        ("WINDOW", {"close_date": date(2025, 11, 27)}, "fail"),
        ("SIZE", {"size_percent": Decimal("0")}, "pass"),
        ("SIZE", {"size_percent": Decimal("25")}, "pass"),
        ("SIZE", {"size_percent": Decimal("25.01")}, "fail"),
    ],
)
def test_limits(rule, changes, result):
    assert one(rule, **changes).result == result


@pytest.mark.parametrize(
    ("rule", "missing", "reason"),
    [
        ("LETTER", "record_date", "The record date is missing."),
        ("LETTER", "letter_date", "The letter of offer date is missing."),
        ("OPENING", "record_date", "The record date is missing."),
        ("OPENING", "open_date", "The opening date is missing."),
        ("WINDOW", "open_date", "The opening date is missing."),
        ("WINDOW", "close_date", "The closing date is missing."),
        ("SIZE", "size_percent", "The size of the buyback is missing."),
    ],
)
def test_missing_facts_are_not_checked(rule, missing, reason):
    found = one(rule, **{missing: None})
    assert (found.result, found.reason) == ("not_checked", reason)


@pytest.mark.parametrize(
    ("rule", "changes", "reason"),
    [
        ("LETTER", {"letter_date": date(2025, 11, 13)}, "is before the record date"),
        ("OPENING", {"open_date": date(2025, 11, 13)}, "is before the record date"),
        ("WINDOW", {"close_date": date(2025, 11, 19)}, "is before the opening date"),
        ("SIZE", dict.fromkeys(INFOSYS), "dates of the offer are missing"),
    ],
)
def test_contradicting_dates_never_pass(rule, changes, reason):
    found = one(rule, **changes)
    assert found.result == "not_checked" and reason in found.reason


@pytest.mark.parametrize("rule", RULES["BUYBACK"], ids=lambda rule: rule.id)
def test_rules_start_on_9_march_2023(rule):
    name = rule.id.removeprefix("BUYBACK-")
    assert "wasn't in force" in one(name, record_date=date(2023, 3, 8)).reason
    assert "wasn't in force" not in one(name, record_date=date(2023, 3, 9)).reason


def test_years_without_a_holiday_list_are_not_checked():
    year = max(HOLIDAYS) + 1
    found = one("WINDOW", open_date=date(year, 1, 3), close_date=date(year, 1, 7))
    assert found.result == "not_checked"
    assert str(year) in found.reason
    with pytest.raises(NoCalendar):
        is_working_day(date(year, 1, 3))


def test_calendar_is_sebis_and_not_the_stock_exchanges():
    assert not is_working_day(date(2026, 3, 19))  # Gudhi Padwa: SEBI closed, exchanges open
    assert count_working_days(date(2025, 10, 20), date(2025, 10, 24)) == 3  # Diwali, 21 and 22


def test_holidays_are_real_weekdays():
    for year, days in HOLIDAYS.items():
        for day in days.split():
            assert date.fromisoformat(f"{year}-{day}").weekday() < 5


# ---- Open offers and rights issues ----

TBZ = {  # the revised dates of a real open offer in 2026
    "offer_price": Decimal("249.61"),
    "size_percent": Decimal("26"),
    "negotiated_price": Decimal("209"),
    "average_price": Decimal("249.61"),
    "identified_date": date(2026, 11, 27),
    "open_date": date(2026, 12, 11),
    "close_date": date(2026, 12, 24),
    "payment_date": date(2027, 1, 8),
}
JTL = {  # a real rights issue in 2026
    "record_date": date(2026, 11, 27),
    "open_date": date(2026, 12, 4),
    "renounce_date": date(2026, 12, 9),
    "close_date": date(2026, 12, 14),
}


@pytest.mark.parametrize(
    ("event", "rule", "changes", "result"),
    [
        ("OPEN_OFFER", "OPEN-OFFER-SIZE", {}, "pass"),
        # Allowed in some cases, so it can't be called a fail.
        ("OPEN_OFFER", "OPEN-OFFER-SIZE", {"size_percent": Decimal("25.88")}, "not_checked"),
        ("OPEN_OFFER", "OPEN-OFFER-SIZE", {"size_percent": None}, "not_checked"),
        ("OPEN_OFFER", "OPEN-OFFER-IDENTIFIED", {}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-IDENTIFIED", {"identified_date": date(2026, 11, 26)}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-IDENTIFIED", {"identified_date": date(2026, 11, 30)}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-WINDOW", {}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-WINDOW", {"close_date": date(2026, 12, 23)}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-WINDOW", {"close_date": date(2026, 12, 28)}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-PAYMENT", {}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-PAYMENT", {"payment_date": date(2027, 1, 7)}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-PAYMENT", {"payment_date": date(2027, 1, 11)}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-PRICE", {}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-PRICE", {"offer_price": Decimal("249.60")}, "fail"),
        ("OPEN_OFFER", "OPEN-OFFER-PRICE", {"average_price": None}, "pass"),
        ("OPEN_OFFER", "OPEN-OFFER-PRICE", {"negotiated_price": Decimal("250")}, "fail"),
        (
            "OPEN_OFFER",
            "OPEN-OFFER-PRICE",
            {"average_price": None, "negotiated_price": None},
            "not_checked",
        ),
        ("RIGHTS_ISSUE", "RIGHTS-PERIOD", {}, "pass"),
        ("RIGHTS_ISSUE", "RIGHTS-PERIOD", {"open_date": date(2026, 12, 8)}, "pass"),  # 7 days
        ("RIGHTS_ISSUE", "RIGHTS-PERIOD", {"open_date": date(2026, 12, 9)}, "fail"),
        ("RIGHTS_ISSUE", "RIGHTS-PERIOD", {"close_date": date(2027, 1, 2)}, "pass"),  # 30 days
        ("RIGHTS_ISSUE", "RIGHTS-PERIOD", {"close_date": date(2027, 1, 3)}, "fail"),
        ("RIGHTS_ISSUE", "RIGHTS-TRADING", {}, "pass"),
        ("RIGHTS_ISSUE", "RIGHTS-TRADING", {"renounce_date": date(2026, 12, 10)}, "fail"),
        ("RIGHTS_ISSUE", "RIGHTS-TRADING", {"renounce_date": None}, "not_checked"),
    ],
)
def test_the_limits_of_the_other_types(event, rule, changes, result):
    facts = (TBZ if event == "OPEN_OFFER" else JTL) | changes
    found = {c.id: c for c in check(event, Offer(**facts))}
    assert set(found) == {rule.id for rule in RULES[event]}
    assert found[rule].result == result, found[rule].reason


def test_schemes_have_no_checks():
    assert check("MERGER", Offer()) == check("DEMERGER", Offer()) == []
