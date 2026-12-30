"""SEBI rules that a filing can be checked against, by type of filing.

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
TAKEOVERS = "https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1785911192198.pdf"
CAPITAL_ISSUES = "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2026/1774592300989.pdf"
RIGHTS = "https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1770636136785.pdf"


class Check(BaseModel):
    id: str
    title: str
    result: Literal["pass", "fail", "not_checked"]
    reason: str
    reference: str
    url: str
    start: date
    end: date | None
    # Whether the filing itself may say more about this result, so that the auditor can look for it.
    explainable: bool = False


@dataclass(frozen=True)
class Offer:
    """What is known about an offer. Every type of filing has some of these."""

    record_date: date | None = None
    identified_date: date | None = None
    letter_date: date | None = None
    open_date: date | None = None
    renounce_date: date | None = None
    close_date: date | None = None
    payment_date: date | None = None
    size_percent: Decimal | None = None
    offer_price: Decimal | None = None
    negotiated_price: Decimal | None = None
    average_price: Decimal | None = None


class _NotGiven(Exception):
    """The offer's own facts are missing or contradict each other."""


class _Unsettled(Exception):
    """The facts are known, but the rule has exceptions or cases that they don't settle."""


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


# ---- Open offers ----


def _open_size(offer: Offer) -> tuple[bool, str]:
    size = _need(offer.size_percent, "The size of the open offer")
    if size < 26:
        # Smaller offers can be right, and the letter's own terms don't settle that.
        raise _Unsettled(
            f"{size:f}% is below 26%. That is allowed in some cases, such as a voluntary offer or "
            "when the public holds fewer shares. See what the letter says about it."
        )
    return True, f"{size:f}% of all shares. At least 26% is needed."


def _identified(offer: Offer) -> tuple[bool, str]:
    before = working_days_after(
        *_period(offer.identified_date, "The identified date", offer.open_date, "The opening date")
    )
    return before == 10, f"{_days(before)} before the offer opens. It must be the 10th."


def _open_window(offer: Offer) -> tuple[bool, str]:
    length = count_working_days(
        *_period(offer.open_date, "The opening date", offer.close_date, "The closing date")
    )
    return length == 10, f"Open for {_days(length)}. It must be exactly 10."


def _open_payment(offer: Offer) -> tuple[bool, str]:
    taken = working_days_after(
        *_period(offer.close_date, "The closing date", offer.payment_date, "The payment date")
    )
    return taken <= 10, f"Paid within {_days(taken)} after the offer closes. The limit is 10."


def _floor(offer: Offer) -> tuple[bool, str]:
    price = _need(offer.offer_price, "The offer price")
    floors = [
        (floor, name)
        for floor, name in (
            (offer.negotiated_price, "the price agreed with the sellers"),
            (offer.average_price, "the 60-day average market price"),
        )
        if floor is not None
    ]
    if not floors:
        raise _Unsettled("The letter gives neither an agreed price nor a 60-day average price.")
    text = " and ".join(f"{name} (₹{floor:f})" for floor, name in floors)
    if price < max(floors)[0]:
        return False, f"The offer price of ₹{price:f} is below {text}."
    return True, (
        f"The offer price of ₹{price:f} isn't below {text}. The rule has other minimum prices "
        "too, which aren't checked."
    )


# ---- Rights issues ----


def _issue_period(offer: Offer) -> tuple[bool, str]:
    first, last = _period(offer.open_date, "The opening date", offer.close_date, "The closing date")
    days = (last - first).days + 1
    return 7 <= days <= 30, f"Open for {days} days. It must be 7 to 30."


def _rights_trading(offer: Offer) -> tuple[bool, str]:
    left = working_days_after(
        *_period(
            offer.renounce_date,
            "The last day to sell the rights",
            offer.close_date,
            "The closing date",
        )
    )
    return left >= 3, (
        f"Trading in the rights ends {_days(left)} before the issue, counted with SEBI's own "
        "holidays. It must be at least 3."
    )


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    reference: str
    start: date
    end: date | None
    test: Callable[[Offer], tuple[bool, str]]
    facts: tuple[str, ...]  # the terms that the test uses
    question: str  # what the auditor asks the filing if this isn't a pass
    url: str = REGULATIONS


_2023 = date(2023, 3, 9)
_REGULATIONS_2018 = "SEBI Buy-Back Regulations 2018, regulation"

_BUYBACK = [
    Rule(
        "BUYBACK-LETTER",
        "Letter of offer sent within 2 working days",
        f"{_REGULATIONS_2018} 8(i) and 9(ii)",
        _2023,
        None,
        _letter,
        ("record_date", "letter_date"),
        "When is the letter of offer sent after the record date, and why then?",
    ),
    Rule(
        "BUYBACK-OPENING",
        "Offer opened within 4 working days",
        f"{_REGULATIONS_2018} 9(v)",
        _2023,
        None,
        _opening,
        ("record_date", "open_date"),
        "When does the buyback open after the record date, and why then?",
    ),
    Rule(
        "BUYBACK-WINDOW",
        "Offer open for 5 working days",
        f"{_REGULATIONS_2018} 9(vi)",
        _2023,
        None,
        _window,
        ("open_date", "close_date"),
        "How long is the buyback open, and why?",
    ),
    Rule(
        "BUYBACK-SIZE",
        "Buyback no larger than 25% of capital and free reserves",
        f"{_REGULATIONS_2018} 4(i)",
        _2023,
        None,
        _size,
        ("size_percent",),
        "How large is the buyback compared with paid-up capital and free reserves, and "
        "which limit applies?",
    ),
]

_2011 = date(2011, 10, 22)  # when the Takeover Regulations took effect
_TAKEOVER = "SEBI Takeover Regulations 2011, regulation"
_OPEN_OFFER = [
    Rule(
        "OPEN-OFFER-SIZE",
        "Open offer for at least 26% of all shares",
        f"{_TAKEOVER} 7(1)",
        _2011,
        None,
        _open_size,
        ("size_percent",),
        "Why is the open offer for less than 26% of the shares?",
        TAKEOVERS,
    ),
    Rule(
        "OPEN-OFFER-IDENTIFIED",
        "Identified date 10 working days before the offer opens",
        f"{_TAKEOVER} 2(1)(k)",
        _2011,
        None,
        _identified,
        ("identified_date", "open_date"),
        "How is the identified date set, and was the schedule changed?",
        TAKEOVERS,
    ),
    Rule(
        "OPEN-OFFER-WINDOW",
        "Offer open for 10 working days",
        f"{_TAKEOVER} 18(8)",
        _2011,
        None,
        _open_window,
        ("open_date", "close_date"),
        "How long is the open offer open, and was the schedule changed?",
        TAKEOVERS,
    ),
    Rule(
        "OPEN-OFFER-PAYMENT",
        "Shareholders paid within 10 working days",
        f"{_TAKEOVER} 18(10)",
        _2011,
        None,
        _open_payment,
        ("close_date", "payment_date"),
        "When are shareholders paid after the offer closes, and why then?",
        TAKEOVERS,
    ),
    Rule(
        "OPEN-OFFER-PRICE",
        "Offer price not below the agreed price or the 60-day average",
        f"{_TAKEOVER} 8(2)(a) and (d)",
        _2011,
        None,
        _floor,
        ("offer_price", "negotiated_price", "average_price"),
        "How is the offer price justified, and which minimum prices apply?",
        TAKEOVERS,
    ),
]

_ICDR = "SEBI master circular on capital issues,"
_RIGHTS_ISSUE = [
    Rule(
        "RIGHTS-PERIOD",
        "Issue open for 7 to 30 days",
        f"{_ICDR} chapter 2, paragraph 1.6",
        date(2025, 4, 7),
        None,
        _issue_period,
        ("open_date", "close_date"),
        "How long is the rights issue open, and why?",
        RIGHTS,
    ),
    Rule(
        "RIGHTS-TRADING",
        "Trading in the rights ends at least 3 working days earlier",
        f"{_ICDR} chapter 2, paragraph 1.9.1",
        date(2022, 5, 19),
        None,
        _rights_trading,
        ("renounce_date", "close_date"),
        "When does trading in the rights end before the issue closes, and why then?",
        RIGHTS,
    ),
]

# For mergers and demergers there are none: a company law tribunal decides about those.
RULES = {"BUYBACK": _BUYBACK, "OPEN_OFFER": _OPEN_OFFER, "RIGHTS_ISSUE": _RIGHTS_ISSUE}


def rule_of(rule_id: str) -> Rule | None:
    return next((rule for rules in RULES.values() for rule in rules if rule.id == rule_id), None)


def _run(rule: Rule, offer: Offer) -> tuple[Literal["pass", "fail", "not_checked"], str, bool]:
    """The result, the reason, and whether the filing may explain it."""
    day = offer.record_date or offer.open_date or offer.close_date or offer.payment_date
    if day is None:
        return "not_checked", "The dates of the offer are missing.", False
    if day < rule.start or (rule.end and day > rule.end):
        return "not_checked", f"This rule wasn't in force on {day:%d %b %Y}.", False
    try:
        passed, reason = rule.test(offer)
    except _Unsettled as why:
        return "not_checked", str(why), True
    except (_NotGiven, NoCalendar) as why:
        return "not_checked", str(why), False
    return ("pass" if passed else "fail"), reason, not passed


def check(event: str, offer: Offer) -> list[Check]:
    """`event` is the type of filing, as in `fields.EVENTS`."""
    checks = []
    for rule in RULES.get(event, []):
        result, reason, explainable = _run(rule, offer)
        checks.append(
            Check(
                id=rule.id,
                title=rule.title,
                result=result,
                reason=reason,
                reference=rule.reference,
                url=rule.url,
                start=rule.start,
                end=rule.end,
                explainable=explainable,
            )
        )
    return checks
