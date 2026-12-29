"""What people do with a filing after it was read: correct, take notes, approve or reject.

Every change locks the filing and names the version the person was looking at. If the filing has
changed since, nothing is saved. Every change adds a line to the history.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ValidationError

from caace import rules
from caace.auth import User
from caace.buyback import BuybackInput, BuybackResult, calculate, today_in_india
from caace.fields import BUYBACK, FIELDS, Kind
from caace.pdf import Box
from caace.verify import typed_value

Connection = AsyncConnection[DictRow]

InvestorField = Literal[
    "shares_held",
    "purchase_price",
    "purchase_date",
    "market_price",
    "slab_percent",
    "long_term_gains_used",
    "extra_accepted_percent",
]
Investor = dict[InvestorField, str]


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
    result: BuybackResult | None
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
    return [
        TermGroup(title=group.title, terms=[_term(rows[field.name]) for field in group.fields])
        for group in BUYBACK
    ]


def _term(row: DictRow) -> FilingTerm:
    field = FIELDS[row["name"]]
    term = {**row, "label": field.label, "kind": field.kind, "correction": None}
    if row["by"]:
        term |= {"status": "CORRECTED", "value": row["new_value"], "note": None}
        term["correction"] = {"by": row["by"], "at": row["at"], "reason": row["reason"]}
    return FilingTerm.model_validate(term)


def _all(groups: list[TermGroup]) -> dict[str, FilingTerm]:
    return {term.name: term for group in groups for term in group.terms}


# ---- The outcome ----


def example_investor(groups: list[TermGroup]) -> Investor:
    """A made-up investor to start from. What depends on the filing is left out if it's missing."""
    proven = _proven(groups)
    investor: Investor = {
        "shares_held": "100",
        "slab_percent": "30",
        "long_term_gains_used": "0",
        "extra_accepted_percent": "0",
    }
    if price := proven.get("record_price"):
        investor |= {"market_price": price, "purchase_price": price}
    if day := proven.get("record_date"):
        bought = date.fromisoformat(day)
        investor["purchase_date"] = bought.replace(year=bought.year - 2, day=1).isoformat()
    return investor


def _proven(groups: list[TermGroup]) -> dict[str, str]:
    """Only values with proof in the PDF or set by a person may enter the maths."""
    return {
        name: term.value
        for name, term in _all(groups).items()
        if term.value is not None and term.status in ("VERIFIED", "CORRECTED")
    }


def work_out(groups: list[TermGroup], investor: Investor, today: date) -> ReviewOutcome:
    terms, proven = _all(groups), _proven(groups)
    given: dict[str, str] = {
        name: value for name, value in proven.items() if name in BuybackInput.model_fields
    }
    for who in ("small", "general"):
        if ratio := proven.get(f"{who}_ratio"):
            given[f"{who}_buys"], given[f"{who}_per"] = ratio.split("/")
    given |= {name: value for name, value in investor.items() if value.strip()}

    result, problems = None, []
    try:
        result = calculate(BuybackInput.model_validate(given), today)
    except ValidationError as error:
        problems = _problems(error, terms)
    return ReviewOutcome(
        investor=investor,
        result=result,
        problems=problems,
        checks=result.checks if result else rules.check(_offer(proven)),
    )


def _problems(error: ValidationError, terms: dict[str, FilingTerm]) -> list[Problem]:
    problems: dict[str, Problem] = {}
    for found in error.errors():
        field = str(found["loc"][0])
        for who in ("small", "general"):
            if field in (f"{who}_buys", f"{who}_per"):
                field = f"{who}_ratio"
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


def _offer(proven: dict[str, str]) -> rules.Offer:
    def day(name: str) -> date | None:
        return date.fromisoformat(proven[name]) if name in proven else None

    size = proven.get("size_percent")
    return rules.Offer(
        record_date=day("record_date"),
        letter_date=day("letter_date"),
        open_date=day("open_date"),
        close_date=day("close_date"),
        payment_date=day("payment_date"),
        size_percent=Decimal(size) if size else None,
    )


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
    if name not in FIELDS:
        raise Unknown("This term doesn't exist.")
    value = None
    if typed is not None:
        value = typed_value(FIELDS[name].kind, typed)
        if value is None:
            raise Invalid(_HINTS[FIELDS[name].kind])
    if not reason.strip():
        raise Invalid("Give a reason. It goes into the history.")

    await lock(connection, filing_id, version)
    now = _all(await load_groups(connection, filing_id))[name]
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
    terms = _all(groups)
    unproven = [term.label for term in terms.values() if term.status == "NEEDS_CHECK"]
    if unproven:
        raise Refused(f"These terms still need a check: {', '.join(unproven)}.")
    if not terms["company_name"].value or not terms["offer_price"].value:
        raise Refused("A report needs at least the company and the buyback price.")
    outcome = work_out(groups, investor, today_in_india())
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


class Event(BaseModel):
    id: int
    at: datetime
    by: str | None  # null when CAACE did it by itself
    action: str
    label: str | None
    kind: Kind | None
    old_value: str | None
    new_value: str | None
    reason: str | None


async def load_history(connection: Connection, filing_id: str) -> list[Event]:
    cursor = await connection.execute(
        """SELECT history.*, users.name AS by FROM history LEFT JOIN users ON users.id = user_id
           WHERE filing_id = %s ORDER BY history.id DESC""",
        [filing_id],
    )
    events: list[dict[str, Any]] = []
    for row in await cursor.fetchall():
        field = FIELDS.get(row["term"] or "")
        events.append({**row, "label": field and field.label, "kind": field and field.kind})
    return [Event.model_validate(event) for event in events]
