"""What people do with a filing after it was read: correct, take notes, approve or reject.

Every change locks the filing and names the version the person was looking at. If the filing has
changed since, nothing is saved. Every change adds a line to the history.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import fields
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ValidationError

from caace import buyback, openoffer, rights, rules, swap
from caace.auth import User
from caace.fields import EVENTS, Event, Field, Kind
from caace.inputs import today_in_india
from caace.pdf import Box
from caace.verify import Conflict, Term, typed_value

Connection = AsyncConnection[DictRow]

InvestorField = Literal[
    "shares_held",
    "purchase_price",
    "purchase_date",
    "market_price",
    "slab_percent",
    "long_term_gains_used",
    "extra_accepted_percent",
    "accepted_percent",
    "right_price",
    "new_price",
]
Investor = dict[InvestorField, str]

Result = buyback.BuybackResult | openoffer.OpenOfferResult | rights.RightsResult | swap.SwapResult
# For each type of filing, what the calculation needs and the calculation.
CALCULATIONS: dict[str, tuple[type[BaseModel], Callable[[Any, date], Result]]] = {
    "BUYBACK": (buyback.BuybackInput, buyback.calculate),
    "OPEN_OFFER": (openoffer.OpenOfferInput, openoffer.calculate),
    "RIGHTS_ISSUE": (rights.RightsInput, rights.calculate),
    "MERGER": (swap.MergerInput, swap.merger),
    "DEMERGER": (swap.DemergerInput, swap.demerger),
}


class Refused(Exception):
    """The change wasn't made. The message is for the user."""

    status = 409


class Invalid(Refused):
    status = 422


class Unknown(Refused):
    status = 404


class Correction(BaseModel):
    by: str
    at: datetime
    reason: str


class FilingTerm(BaseModel):
    name: str
    label: str
    kind: Kind
    status: Literal["VERIFIED", "NEEDS_CHECK", "NOT_FOUND", "CORRECTED"]
    value: str | None
    written: str | None
    quote: str | None
    page: int | None
    quote_boxes: list[Box]
    value_boxes: list[Box]
    note: str | None
    conflict: Conflict | None = None  # reports from before this existed don't have it
    correction: Correction | None


class TermGroup(BaseModel):
    title: str
    terms: list[FilingTerm]


class Problem(BaseModel):
    """Why there is no result. `field` is a term of the filing or an input of the investor."""

    field: str
    label: str | None  # only for terms: the site names the investor's inputs itself
    missing: bool
    message: str


class ReviewOutcome(BaseModel):
    investor: Investor
    result: Result | None
    problems: list[Problem]
    checks: list[rules.Check]


class Report(BaseModel):
    """Everything a report shows, fixed at the moment of approval."""

    approved_by: str
    approved_at: datetime
    notes: str
    groups: list[TermGroup]
    outcome: ReviewOutcome


# ---- What the filing says now ----


async def event_of(connection: Connection, filing_id: str) -> Event:
    cursor = await connection.execute("SELECT event_type FROM filings WHERE id = %s", [filing_id])
    row = await cursor.fetchone()
    if not row:
        raise Unknown("This filing doesn't exist.")
    return EVENTS[row["event_type"]]


async def load_groups(connection: Connection, filing_id: str) -> list[TermGroup]:
    """The terms as read from the PDF, with the newest correction of each. Empty until read."""
    cursor = await connection.execute(
        """SELECT terms.*, fix.new_value, fix.reason, fix.at, fix.by
           FROM terms LEFT JOIN LATERAL (
               SELECT new_value, reason, at, users.name AS by
               FROM history JOIN users ON users.id = user_id
               WHERE history.filing_id = terms.filing_id AND term = terms.name
                 AND action = 'CORRECTED'
               ORDER BY history.id DESC LIMIT 1
           ) fix ON true
           WHERE terms.filing_id = %s""",
        [filing_id],
    )
    rows = {row["name"]: row for row in await cursor.fetchall()}
    if not rows:
        return []
    event = await event_of(connection, filing_id)
    return [
        TermGroup(
            title=group.title, terms=[_term(field, rows[field.name]) for field in group.fields]
        )
        for group in event.groups
    ]


def _term(field: Field, row: DictRow) -> FilingTerm:
    term = {**row, "label": field.label, "kind": field.kind, "correction": None}
    if row["by"]:
        term |= {"status": "CORRECTED", "value": row["new_value"], "note": None}
        term["conflict"] = None  # settled
        term["correction"] = {"by": row["by"], "at": row["at"], "reason": row["reason"]}
    return FilingTerm.model_validate(term)


def all_terms(groups: list[TermGroup]) -> dict[str, FilingTerm]:
    return {term.name: term for group in groups for term in group.terms}


# ---- The outcome ----


def example_investor(event: Event, groups: list[TermGroup]) -> Investor:
    """A made-up investor to start from. What depends on the filing is left out if it's missing."""
    proven = proven_values(all_terms(groups))
    investor: Investor = {"shares_held": "100"}
    if event.id not in ("BUYBACK", "OPEN_OFFER"):
        return investor
    investor["long_term_gains_used"] = "0"
    if event.id == "BUYBACK":
        investor |= {"slab_percent": "30", "extra_accepted_percent": "0"}
        price, day = proven.get("record_price"), proven.get("record_date")
    else:
        investor["accepted_percent"] = "100"
        price, day = proven.get("average_price"), proven.get("open_date")
    if price:
        investor |= {"market_price": price, "purchase_price": price}
    if day:
        bought = date.fromisoformat(day)
        investor["purchase_date"] = bought.replace(year=bought.year - 2, day=1).isoformat()
    return investor


def proven_values(terms: Mapping[str, FilingTerm | Term]) -> dict[str, str]:
    """Only values with proof in the PDF or set by a person may enter the maths."""
    return {
        name: term.value
        for name, term in terms.items()
        if term.value is not None and term.status in ("VERIFIED", "CORRECTED")
    }


def work_out(
    event: Event, groups: list[TermGroup], investor: Investor, today: date
) -> ReviewOutcome:
    terms = all_terms(groups)
    proven = proven_values(terms)
    needs, calculate = CALCULATIONS[event.id]
    given: dict[str, str] = dict(proven)
    for name, value in proven.items():
        if terms[name].kind == "ratio":
            who = name.removesuffix("_ratio")
            given[f"{who}_buys"], given[f"{who}_per"] = value.split("/")
    given |= {name: value for name, value in investor.items() if value.strip()}
    given = {name: value for name, value in given.items() if name in needs.model_fields}

    result, problems = None, []
    try:
        result = calculate(needs.model_validate(given), today)
    except ValidationError as error:
        problems = _problems(error, terms)
    return ReviewOutcome(
        investor=investor,
        result=result,
        problems=problems,
        checks=result.checks if result else run_checks(event, terms),
    )


def _problems(error: ValidationError, terms: dict[str, FilingTerm]) -> list[Problem]:
    problems: dict[str, Problem] = {}
    for found in error.errors():
        field = re.sub("_(buys|per)$", "_ratio", str(found["loc"][0]))
        term = terms.get(field)
        missing = found["type"] == "missing"
        message = found["msg"].removeprefix("Value error, ")
        if missing and term:
            unproven = term.status == "NEEDS_CHECK"
            message = "Needs a check first." if unproven else "The filing doesn't give this."
        problems.setdefault(
            field,
            Problem(
                field=field, label=term.label if term else None, missing=missing, message=message
            ),
        )
    return list(problems.values())


def run_checks(event: Event, terms: Mapping[str, FilingTerm | Term]) -> list[rules.Check]:
    proven = proven_values(terms)
    facts: dict[str, Any] = {}
    for field in fields(rules.Offer):
        if value := proven.get(field.name):
            is_day = field.name.endswith("_date")
            facts[field.name] = date.fromisoformat(value) if is_day else Decimal(value)
    return rules.check(event.id, rules.Offer(**facts))


# ---- Changes ----


async def remember(
    connection: Connection,
    filing_id: str,
    action: str,
    user: User | None = None,
    **details: str | None,
) -> None:
    await connection.execute(
        """INSERT INTO history (filing_id, user_id, action, term, old_value, new_value, reason)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        [filing_id, user.id if user else None, action]
        + [details.get(name) for name in ("term", "old_value", "new_value", "reason")],
    )


_CLOSED = {
    "SEARCHING": "An agent is searching this filing right now. Wait until it is done.",
    "FINALISING": "This filing is already approved.",
    "COMPLETED": "This filing is already approved.",
    "REJECTED": "This filing is already rejected.",
}


async def lock(connection: Connection, filing_id: str, version: int) -> DictRow:
    """Lock the filing until the caller's transaction ends, and count the change."""
    cursor = await connection.execute(
        "SELECT status, version, notes FROM filings WHERE id = %s FOR UPDATE", [filing_id]
    )
    filing = await cursor.fetchone()
    if not filing:
        raise Unknown("This filing doesn't exist.")
    if filing["status"] != "IN_REVIEW":
        raise Refused(_CLOSED.get(filing["status"], "This filing isn't ready for review."))
    if filing["version"] != version:
        raise Refused(
            "Someone else changed this filing in the meantime, so nothing was saved. "
            "Look at the latest values, then try again."
        )
    await connection.execute("UPDATE filings SET version = version + 1 WHERE id = %s", [filing_id])
    return filing


_HINTS: dict[Kind, str] = {
    "name": "Type a name.",
    "money": "Type one amount in rupees, such as 1,800 or 18,000 crore.",
    "count": "Type one whole number, such as 10,00,00,000.",
    "percent": "Type one percentage up to 100, such as 24.31.",
    "date": "Choose a date that exists.",
    "ratio": "Type two whole numbers, such as 2 for every 11. The first can't be larger.",
    "yes_no": "Choose Yes or No.",
}
_SWAP_HINT = "Type two numbers, such as 3 for every 2."


async def correct(
    connection: Connection,
    filing_id: str,
    user: User,
    *,
    version: int,
    name: str,
    typed: str | None,
    reason: str,
) -> None:
    """Replace a term's value. `typed` is None if the filing doesn't state it."""
    field = (await event_of(connection, filing_id)).fields.get(name)
    if not field:
        raise Unknown("This term doesn't exist.")
    value = None
    if typed is not None:
        value = typed_value(field, typed)
        if value is None:
            raise Invalid(_SWAP_HINT if field.swap else _HINTS[field.kind])
    if not reason.strip():
        raise Invalid("Give a reason. It goes into the history.")

    await lock(connection, filing_id, version)
    now = all_terms(await load_groups(connection, filing_id))[name]
    if now.value == value and now.status != "NEEDS_CHECK":
        raise Invalid("That is already the value.")
    await remember(
        connection,
        filing_id,
        "CORRECTED",
        user,
        term=name,
        old_value=now.value,
        new_value=value,
        reason=reason.strip(),
    )
    if name == "company_name":
        await connection.execute(
            "UPDATE filings SET company_name = %s WHERE id = %s", [value, filing_id]
        )


async def take_notes(
    connection: Connection, filing_id: str, user: User, *, version: int, notes: str
) -> None:
    filing = await lock(connection, filing_id, version)
    if filing["notes"] == notes.strip():
        raise Invalid("The notes haven't changed.")
    await connection.execute(
        "UPDATE filings SET notes = %s WHERE id = %s", [notes.strip(), filing_id]
    )
    await remember(
        connection, filing_id, "NOTED", user, old_value=filing["notes"], new_value=notes.strip()
    )


async def approve(
    connection: Connection, filing_id: str, user: User, *, version: int, investor: Investor
) -> None:
    """Fix the report's content. The caller queues the workflow, which adds the summary."""
    filing = await lock(connection, filing_id, version)
    groups = await load_groups(connection, filing_id)
    terms = all_terms(groups)
    unproven = [term.label for term in terms.values() if term.status == "NEEDS_CHECK"]
    if unproven:
        raise Refused(f"These terms still need a check: {', '.join(unproven)}.")
    event = await event_of(connection, filing_id)
    if not all(terms[name].value for name in event.needed):
        raise Refused(f"A report needs at least {event.needed_text}.")
    outcome = work_out(event, groups, investor, today_in_india())
    offer_complete = not any(problem.label for problem in outcome.problems)
    if any(not p.label and (offer_complete or not p.missing) for p in outcome.problems):
        raise Refused("Some of the investor's values are missing or wrong. See the Outcome tab.")
    report = Report(
        approved_by=user.name,
        approved_at=datetime.now(UTC),
        notes=filing["notes"],
        groups=groups,
        outcome=outcome,
    )
    await connection.execute(
        "INSERT INTO reports (filing_id, content) VALUES (%s, %s)",
        [filing_id, Jsonb(report.model_dump(mode="json"))],
    )
    await connection.execute("UPDATE filings SET status = 'FINALISING' WHERE id = %s", [filing_id])
    await remember(connection, filing_id, "APPROVED", user)


async def reject(
    connection: Connection, filing_id: str, user: User, *, version: int, reason: str
) -> None:
    if not reason.strip():
        raise Invalid("Give a reason. It goes into the history.")
    await lock(connection, filing_id, version)
    await connection.execute("UPDATE filings SET status = 'REJECTED' WHERE id = %s", [filing_id])
    await remember(connection, filing_id, "REJECTED", user, reason=reason.strip())


# ---- History ----


class Change(BaseModel):
    id: int
    at: datetime
    by: str | None  # null when CAACE did it by itself
    action: str
    label: str | None
    kind: Kind | None
    old_value: str | None
    new_value: str | None
    reason: str | None


async def load_history(connection: Connection, filing_id: str) -> list[Change]:
    cursor = await connection.execute(
        """SELECT history.*, users.name AS by FROM history LEFT JOIN users ON users.id = user_id
           WHERE filing_id = %s ORDER BY history.id DESC""",
        [filing_id],
    )
    fields_ = (await event_of(connection, filing_id)).fields
    changes: list[dict[str, Any]] = []
    for row in await cursor.fetchall():
        field = fields_.get(row["term"] or "")
        changes.append({**row, "label": field and field.label, "kind": field and field.kind})
    return [Change.model_validate(change) for change in changes]
