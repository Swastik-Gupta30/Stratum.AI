"""SEBI rules a tender-offer buyback can be checked against.

A rule never guesses. If a date is missing, or the rule wasn't in force yet, the result is
"not checked" and says why.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from caace.workdays import NoCalendar, count_working_days, working_days_after

REGULATIONS = "https://www.sebi.gov.in/sebi_data/attachdocs/jul-2026/1784895062551.pdf"


class Check(BaseModel):
    id: str
    title: str
    result: Literal["pass", "fail", "not_checked"]
    reason: str
    reference: str
    url: str
    start: date
    end: date | None


@dataclass(frozen=True)
class Offer:
    record_date: date | None
    letter_date: date | None
    open_date: date | None
    close_date: date | None
    payment_date: date | None
    size_percent: Decimal | None


class _NotGiven(Exception):
    """The offer's own facts are missing or contradict each other."""


def _need[T](value: T | None, name: str) -> T:
    if value is None:
        raise _NotGiven(f"{name} is missing.")
    return value


def _period(
    first: date | None, first_name: str, last: date | None, last_name: str
) -> tuple[date, date]:
    start, end = _need(first, first_name), _need(last, last_name)
    if end < start:
        raise _NotGiven(f"{last_name} is before {first_name[0].lower()}{first_name[1:]}.")
    return start, end


def _days(count: int) -> str:
    return f"{count} working day{'' if count == 1 else 's'}"


def _letter(offer: Offer) -> tuple[bool, str]:
    taken = working_days_after(
        *_period(
            offer.record_date, "The record date", offer.letter_date, "The letter of offer date"
        )
    )
    return taken <= 2, f"Sent {_days(taken)} after the record date. The limit is 2."


def _opening(offer: Offer) -> tuple[bool, str]:
    taken = working_days_after(
        *_period(offer.record_date, "The record date", offer.open_date, "The opening date")
    )
    return taken <= 4, f"Opened {_days(taken)} after the record date. The limit is 4."


def _window(offer: Offer) -> tuple[bool, str]:
    length = count_working_days(
        *_period(offer.open_date, "The opening date", offer.close_date, "The closing date")
    )
    return length == 5, f"Open for {_days(length)}. It must be exactly 5."


def _size(offer: Offer) -> tuple[bool, str]:
    size = _need(offer.size_percent, "The size of the buyback")
    return size <= 25, f"{size:f}% of paid-up capital and free reserves. The limit is 25%."


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    reference: str
    start: date
    end: date | None
    test: Callable[[Offer], tuple[bool, str]]


_2023 = date(2023, 3, 9)
_REGULATIONS_2018 = "SEBI Buy-Back Regulations 2018, regulation"

RULES = [
    Rule(
        "BUYBACK-LETTER",
        "Letter of offer sent within 2 working days",
        f"{_REGULATIONS_2018} 8(i) and 9(ii)",
        _2023,
        None,
        _letter,
    ),
    Rule(
        "BUYBACK-OPENING",
        "Offer opened within 4 working days",
        f"{_REGULATIONS_2018} 9(v)",
        _2023,
        None,
        _opening,
    ),
    Rule(
        "BUYBACK-WINDOW",
        "Offer open for 5 working days",
        f"{_REGULATIONS_2018} 9(vi)",
        _2023,
        None,
        _window,
    ),
    Rule(
        "BUYBACK-SIZE",
        "Buyback no larger than 25% of capital and free reserves",
        f"{_REGULATIONS_2018} 4(i)",
        _2023,
        None,
        _size,
    ),
]


def _run(rule: Rule, offer: Offer) -> tuple[Literal["pass", "fail", "not_checked"], str]:
    day = offer.record_date or offer.open_date or offer.payment_date
    if day is None:
        return "not_checked", "The dates of the offer are missing."
    if day < rule.start or (rule.end and day > rule.end):
        return "not_checked", f"This rule wasn't in force on {day:%d %b %Y}."
    try:
        passed, reason = rule.test(offer)
    except (_NotGiven, NoCalendar) as why:
        return "not_checked", str(why)
    return ("pass" if passed else "fail"), reason


def check(offer: Offer) -> list[Check]:
    checks = []
    for rule in RULES:
        result, reason = _run(rule, offer)
        checks.append(
            Check(
                id=rule.id,
                title=rule.title,
                result=result,
                reason=reason,
                reference=rule.reference,
                url=REGULATIONS,
                start=rule.start,
                end=rule.end,
            )
        )
    return checks
