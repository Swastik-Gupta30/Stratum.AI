"""The quote check: is what the AI said really in the filing?

The AI's answer is only a claim. A term is Verified when its quote is in the PDF word for word,
the quote is about that term, and the value inside it matches. The saved value is then read from
the PDF's own text, never from the AI's answer.
"""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Literal, TypedDict

from caace.fields import Event, Field, Kind
from caace.pdf import Box, Page


class Conflict(TypedDict):
    """Where the filing gives another value for a term."""

    page: int
    quote: str
    quote_boxes: list[Box]


@dataclass(frozen=True)
class Term:
    name: str
    status: Literal["VERIFIED", "NEEDS_CHECK", "NOT_FOUND"]
    value: str | None = None
    written: str | None = None
    quote: str | None = None
    page: int | None = None
    quote_boxes: list[Box] = field(default_factory=list)
    value_boxes: list[Box] = field(default_factory=list)
    note: str | None = None
    proven: bool = False  # the quote proves the value, whatever else speaks against it
    doubt: str | None = None  # what the critic holds against it
    conflict: Conflict | None = None


def verify(asked: Field, value: str | None, quote: str | None, pages: list[Page]) -> Term:
    if not value or not value.strip():
        return Term(asked.name, "NOT_FOUND")
    if not quote or not quote.strip():
        return _unproven(asked, value, None, "The AI gave no quote for this.")

    best: Term | None = None
    for page, start, end in _find(quote, pages):
        term = _check(asked, value, page, start, end)
        if term.status == "VERIFIED":
            return term
        best = best or term
    return best or _unproven(asked, value, quote, "The AI's quote isn't in the filing.")


def assess(
    event: Event,
    claims: dict[str, tuple[str | None, str | None]],
    doubts: dict[str, str],
    pages: list[Page],
) -> list[Term]:
    """Every term as people will see it. `claims` has the AI's value and quote for each term, and
    `doubts` what the critic holds against some of them. A doubt can only lower a term.
    """
    checked = [verify(asked, *claims[name], pages) for name, asked in event.fields.items()]
    dates = proven_dates(event, checked)
    terms = [
        replace(
            with_conflict(event.fields[term.name], term, pages, dates),
            doubt=doubts.get(term.name),
        )
        for term in checked
    ]
    return settle(event, terms, {})


def proven_dates(event: Event, terms: list[Term]) -> list[date]:
    return [
        date.fromisoformat(term.value)
        for term in terms
        if term.proven and term.value and event.fields[term.name].kind == "date"
    ]


def settle(event: Event, terms: list[Term], set_by_people: dict[str, str | None]) -> list[Term]:
    """Work out again which of the proven terms can count as Verified: those that nothing speaks
    against. Values that people set count too, and nothing changes those.
    """
    values = {term.name: term.value for term in terms if term.proven} | set_by_people
    notes = disagreements(event, {name: value for name, value in values.items() if value})
    settled = []
    for term in terms:
        if term.proven and term.name not in set_by_people:
            doubted = f"The critic doubts this: {term.doubt}" if term.doubt else None
            note = doubted or _contradicted(term.conflict) or notes.get(term.name)
            term = replace(term, status="NEEDS_CHECK" if note else "VERIFIED", note=note)
        settled.append(term)
    return settled


def disagreements(event: Event, values: dict[str, str]) -> dict[str, str]:
    """Values that can't all be right, so at least one was misread. By term, with the reason.

    Not for SEBI's rules: a filing that breaks one was read correctly, and has to show as a fail.
    """
    found: dict[str, str] = {}
    amounts = ("offer_price", "max_shares", "offer_size")
    if all(name in values for name in amounts):
        price, shares, size = (Decimal(values[name]) for name in amounts)
        # Companies round the amount or the number of shares.
        if abs(price * shares - size) > size / 100:
            text = "Price times shares isn't the total amount, so one of the three may be wrong."
            found |= dict.fromkeys(amounts, text)
    known = [name for name in event.order if name in values]
    for earlier, later in pairwise(known):
        if values[earlier] > values[later]:
            first, then = event.fields[earlier], event.fields[later]
            text = f"{first.label} is after {_title(then)}, so one may be wrong."
            found |= {earlier: text, later: text}
    return found


# Only words like these may stand between what a value is called and the value.
_LINK = re.compile(
    r"""(?:["”’')*#\s|:,(–-]|₹|`
    |\bas\s+per\s+the\s+[a-z\s]{3,50}?(?=\s+is\b)
    |\b(?:is|as|on|of|at|being|namely|fixed|the\s+date|up\s*to|shall\s+be|will\s+be|inr)\b
    |\b(?:i\.?\s?e|viz|rs)\b\.?
    |\bfor\s+(?:the|this)\s+(?:buy-?\s?back|open\s+offer|offer|issue|scheme)\b
    |\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b)*""",
    re.IGNORECASE | re.VERBOSE,
)
# "September 1, 2026, shall be the Second Appointed Date"
_LINK_BACK = re.compile(
    r"\W*(?:(?:is|being|as|shall\s+be|will\s+be)\s+(?:also\s+)?the\s+(?:\w+\s+)?"
    r"|\(\W*(?:the\s+)?)",
    re.IGNORECASE,
)
# A cell that starts with what the value is called, and the value in the next one.
_CELL_START = re.compile(r"(?:^|[|\n])[^|\n]{0,15}$")
_CELL_END = re.compile(r"[^|.\d\n]{0,160}\|")
# "Prior to the Record Date, i.e. …" gives another date, and "… multiplied by the Offer Price,
# i.e. …" another amount.
_ONLY_NAMED = re.compile(
    r"\b(?:prior\s+to|before|preceding|from|after|until|till|than|post|including|multiplied\s+by"
    r"|participate\s+in|determination\s+of)\s+(?:the\s+)?$|%\s+of\s+the\s+$",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\s*(?:\([^)]*\)\s*)?(?:to|till|until|and|-|–)\s", re.IGNORECASE)
_PARTLY_PAID = re.compile(r"(?:(?!fully)[^|]){0,120}\bpartly", re.IGNORECASE)
# "20 days from June 16, 2026 (being the last date for payment)": the start of a period, which may
# be the day on which it should have happened.
_COUNTED_FROM = re.compile(r"\b(?:days?|period)\b[^.|]{0,40}\bfrom\s+$", re.IGNORECASE)
_SAME_EVENT = timedelta(days=183)
_JUST_BEFORE = timedelta(days=3)  # a weekend can be in between


def contradictions(
    asked: Field, term: Term, pages: list[Page], dates: list[date] | None = None
) -> Iterator[tuple[Page, int, int]]:
    """Every place where the filing gives another value for a proven term. `dates` are the proven
    dates of the filing: they tell its own event from an earlier one.
    """
    if not term.proven or not term.value or not asked.stated:
        return
    for page in pages:
        for called in asked.stated.finditer(page.text):
            found = _stated_at(asked, page.text, called)
            if not found or found.value == term.value:
                continue
            if asked.kind == "date":
                apart = date.fromisoformat(found.value) - date.fromisoformat(term.value)
                if abs(apart) > _SAME_EVENT:  # such as the record date of an earlier dividend
                    continue
                if (
                    asked.exact
                    and asked.exact.search(term.quote or "")
                    and not asked.exact.search(called[0])
                    and -_JUST_BEFORE <= apart < timedelta(0)
                ):
                    continue
            elif _is_earlier(page.text, called.start(), found.end, dates or []):
                continue
            yield page, min(called.start(), found.start), max(called.end(), found.end)


def _is_earlier(text: str, start: int, end: int, dates: list[date]) -> bool:
    """Whether the sentence is about another event, such as the buyback of two years ago: it has a
    date, and none of its dates is near one of this event.
    """
    begin = max(text.rfind(". ", 0, start), text.rfind(".\n", 0, start)) + 1
    until = re.compile(r"\.\s|$").search(text, end)
    named = _dates(text[begin : until.start() if until else end])
    days = [date.fromisoformat(found.value) for found in named]
    return bool(days and dates) and all(
        abs(day - known) > _SAME_EVENT for day in days for known in dates
    )


def with_conflict(
    asked: Field, term: Term, pages: list[Page], dates: list[date] | None = None
) -> Term:
    """The term, with the first place where the filing gives another value for it.

    A quote only shows that its value is in the filing. Code can't tell which of two values is the
    right one, so a person has to.
    """
    for page, start, end in contradictions(asked, term, pages, dates):
        quote = " ".join(page.text[start:end].split())
        boxes = _boxes(page, start, end)
        return replace(term, conflict=Conflict(page=page.number, quote=quote, quote_boxes=boxes))
    return term


def _contradicted(conflict: Conflict | None) -> str | None:
    if not conflict:
        return None
    return f"The filing gives another value on page {conflict['page']}: “{conflict['quote']}”."


def _stated_at(asked: Field, text: str, called: re.Match[str]) -> "Value | None":
    """The value that `text` gives right next to what it is called."""
    before, after = text[max(0, called.start() - 80) : called.start()], text[called.end() :][:300]
    if _ONLY_NAMED.search(before):
        return None
    if asked.kind == "date":
        for found in read_values("date", before):
            if _LINK_BACK.fullmatch(before, found.end):
                if _COUNTED_FROM.search(before[: found.start]):
                    return None
                shift = called.start() - len(before)
                return Value(shift + found.start, shift + found.end, found.value)
    starts_cell = _CELL_START.search(before)
    cell = _CELL_END.match(after) if starts_cell else None
    values = list(read_values(asked.kind, after, in_cell=asked.in_cell))
    for start in (0, cell.end() if cell else 0):
        link = _LINK.match(after, start)
        reached = link.end() if link else start
        # The sign of an amount is part of the value, and also a word that may stand before it.
        first = next((value for value in values if value.end > reached), None)
        if first and start <= first.start <= reached:
            break
    else:
        return None
    if "|" in after[: first.start] and not starts_cell:  # the row is about something else
        return None
    if asked.kind == "date" and (
        _RANGE.match(after, first.end) or _runs_together(asked, after, 0, first, values)
    ):
        return None
    if asked.kind == "money" and _PARTLY_PAID.match(after, first.end):
        return None
    if asked.revised:
        first = _last_date(first, values, after)
    return Value(called.end() + first.start, called.end() + first.end, first.value)


def surroundings(term: Term, pages: list[Page], around: int = 250) -> str:
    """The text around a term's quote, on its page."""
    text = next(page.text for page in pages if page.number == term.page)
    start, end = next(_spans(term.quote or "", text))
    return text[max(0, start - around) : end + around]


def _unproven(asked: Field, value: str, quote: str | None, note: str) -> Term:
    return Term(asked.name, "NEEDS_CHECK", written=value, quote=quote, note=note)


def _check(asked: Field, claimed: str, page: Page, start: int, end: int) -> Term:
    if asked.revised:  # the quote may have left out the last column
        end = len(page.text) if (line := page.text.find("\n", end)) < 0 else line
    quote = page.text[start:end]

    def result(found: Value | None, note: str | None) -> Term:
        return Term(
            asked.name,
            "NEEDS_CHECK" if note else "VERIFIED",
            value=found.value if found else None,
            written=" ".join(quote[found.start : found.end].split()) if found else claimed,
            quote=" ".join(quote.split()),
            page=page.number,
            quote_boxes=_boxes(page, start, end),
            value_boxes=_boxes(page, start + found.start, start + found.end) if found else [],
            note=note,
            proven=not note,
        )

    if asked.kind == "name":
        for at, until in _spans(claimed, quote):
            name = _name(quote, at, until)
            if (
                asked.cue.match(quote, until)
                or asked.cue.match(quote, name.end)
                or (asked.before and asked.before.search(quote[:at]))
            ):
                return result(name, None)
        return result(None, f"The quote doesn't show that this is the {_title(asked)}.")

    in_quote = list(read_values(asked.kind, quote, in_cell=asked.in_cell))
    wanted = _claimed_value(asked.kind, claimed)
    matching = [found for found in in_quote if found.value == wanted]
    if not matching:
        return result(None, "The quote doesn't contain this value.")
    cues = list(asked.cue.finditer(quote))
    if not cues:
        return result(matching[0], f"The quote doesn't say that this is the {_title(asked)}.")
    is_only = len({found.value for found in in_quote}) == 1
    note = "The quote has several values, and it isn't clear this is the one."
    for cue in cues:
        after = next((found for found in in_quote if found.start >= cue.end()), None)
        if (
            after
            and asked.kind == "date"
            and _runs_together(asked, quote, cue.end(), after, in_quote)
        ):
            note = "Parts of a table run together here, so the date may belong to something else."
            continue
        if after and asked.revised:
            after = _last_date(after, in_quote, quote)
        if is_only or after in matching:
            return result(after or matching[0], None)
    return result(matching[0], note)


# What can follow a name without being part of it: (formerly known as …), (“the Company”)
_AFTER_NAME = re.compile(r"""[\s,]*\(?\s*formerly\b|\s*\(\s*(?:the\s+)?["“‘']""", re.IGNORECASE)


def _name(quote: str, start: int, end: int) -> "Value":
    """The name in quote[start:end], without what stands around it."""
    if extra := _AFTER_NAME.search(quote, start + 1, end):
        end = extra.start()
    while start < end and quote[start] in "\"“”‘’'":
        start += 1
    end = start + len(quote[start:end].rstrip(",;:\"“”‘’'"))  # the sentence may go on after it
    return Value(start, end, " ".join(quote[start:end].split()))


def _title(asked: Field) -> str:
    return asked.label[0].lower() + asked.label[1:]


_NUMBER = r"\d+(?:,\d+)*(?:\.\d+)?"
_UNITS = {"crore": 10**7, "lakh": 10**5, "lac": 10**5, "million": 10**6, "billion": 10**9}


# ---- Statements about a text ----


@dataclass(frozen=True)
class Proof:
    page: int
    quote: str
    boxes: list[Box]


MIN_QUOTE_LETTERS = 12  # "the Company" is in every filing and proves nothing


def prove(statement: str, quote: str, pages: list[Page]) -> Proof | str:
    """Where the quote of a statement is, or why it proves nothing.

    This can't tell whether the quote means what the statement says. That is for the critic.
    """
    if not statement:
        return "The statement is empty."
    if len(_letters(quote)[0]) < MIN_QUOTE_LETTERS:
        return "The quote is too short to prove anything."
    found = next(_find(quote, pages), None)
    if not found:
        return "The quote isn't in the text."
    page, start, end = found
    words = page.text[start:end]
    if made_up := _stated(statement) - _stated(words, with_parts=True):
        return f"The quote doesn't have this number or date: {', '.join(sorted(made_up))}."
    return Proof(page.number, " ".join(words.split()), _boxes(page, start, end))


def _numbered(words: str, start: int, step: int = 1) -> dict[str, int]:
    return {word: start + at * step for at, word in enumerate(words.split())}


_SMALL = {
    **_numbered("one two three four five six seven eight nine ten eleven twelve thirteen", 1),
    **_numbered("fourteen fifteen sixteen seventeen eighteen nineteen", 14),
    **_numbered("twenty thirty forty fifty sixty seventy eighty ninety", 20, 10),
    # "The tenth working day" is the 10th. Not "first" to "third", which mostly don't count.
    **_numbered("fourth fifth sixth seventh eighth ninth tenth eleventh twelfth", 4),
}
_BIG = {"hundred": 100, "thousand": 1000, **_UNITS}
_WORDS = "|".join([*sorted(_SMALL, key=len, reverse=True), *_BIG])
_IN_WORDS = re.compile(rf"\b(?:{_WORDS})s?(?:[\s-]+(?:and\s+)?(?:{_WORDS})s?)*\b", re.IGNORECASE)
_IN_DIGITS = re.compile(
    rf"(?P<number>{_NUMBER})(?P<units>(?:\s*(?:{'|'.join(_BIG)})s?\b)*)", re.IGNORECASE
)
_FRACTIONS = re.compile(r"\b(?:half|quarter|twice|thrice|double|triple|dozen)\b", re.IGNORECASE)
_MONTH_NAMES = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH_WORD = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may(?=\s+\d)|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.IGNORECASE,
)
# "One" is mostly a pronoun. It counts as a number where something is being counted.
_COUNTED = re.compile(
    r"\s+(?:working|calendar|trading|days?|weeks?|months?|years?|equity|shares?|per\s?cent)\b",
    re.IGNORECASE,
)


def _stated(text: str, *, with_parts: bool = False) -> set[str]:
    """Every number, date and month in `text`, in one format, however it is written.

    `with_parts` adds the day, month and year of each date, so "in March" fits "March 9, 2027".
    """
    found = set()
    text = re.sub(r"[\u2010-\u2015]", "-", text)  # AI likes to write "twenty‑five" with these
    for day in list(_dates(text)):
        found.add(day.value)
        if with_parts:
            year, month, number = day.value.split("-")
            found |= {year, str(int(number)), _MONTH_NAMES[int(month) - 1]}
        text = text[: day.start] + " " * (day.end - day.start) + text[day.end :]
    for match in _IN_DIGITS.finditer(text):
        unit = 1
        for word in re.findall(r"[a-z]+", match["units"].lower()):
            unit *= _BIG[word.removesuffix("s")]
        found.add(_plain(match["number"], unit))
    without_digits = _IN_DIGITS.sub(" # ", text)
    for match in _IN_WORDS.finditer(without_digits):
        words = re.findall(r"[a-z]+", match[0].lower())
        if words != ["one"] or _COUNTED.match(without_digits, match.end()):
            found.add(str(_from_words(words)))
    found |= {match[0].lower() for match in _FRACTIONS.finditer(text)}
    return found | {match[0][:3].lower() for match in _MONTH_WORD.finditer(text)}


def _from_words(words: list[str]) -> int:
    """["twelve", "lakh", "fifty", "thousand"] is 1250000."""
    total = current = 0
    for word in (word if word in _SMALL else word.removesuffix("s") for word in words):
        if word in _SMALL:
            current += _SMALL[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        elif word in _BIG:
            # "one lakh crore" multiplies what is already there
            total, current = (
                (total * _BIG[word], 0)
                if total and not current
                else (total + max(current, 1) * _BIG[word], 0)
            )
    return total + current


# ---- Finding a quote ----


def _letters(text: str) -> tuple[str, list[int]]:
    """Only the letters and digits of `text`, in lower case, and where each one came from.

    Spaces, line breaks and punctuation often differ between a PDF and a quote from it.
    Letters and digits may not.
    """
    letters: list[str] = []
    positions: list[int] = []
    for position, character in enumerate(text):
        for letter in unicodedata.normalize("NFKC", character).lower():
            if letter.isalnum():
                letters.append(letter)
                positions.append(position)
    return "".join(letters), positions


def _spans(wanted: str, text: str) -> Iterator[tuple[int, int]]:
    """Every place where `text` has the same letters and digits as `wanted`, in whole words."""
    needle = _letters(wanted)[0]
    letters, positions = _letters(text)
    at = letters.find(needle) if needle else -1
    while at >= 0:
        start, end = positions[at], positions[at + len(needle) - 1] + 1
        # Take in the whole word at both ends, so "10,000" can't be cut out of "110,000".
        while start and not text[start - 1].isspace():
            start -= 1
        while end < len(text) and not text[end].isspace():
            end += 1
        yield start, end
        at = letters.find(needle, at + 1)


def _find(quote: str, pages: list[Page]) -> Iterator[tuple[Page, int, int]]:
    for page in pages:
        for start, end in _spans(quote, page.text):
            yield page, start, end


def _boxes(page: Page, start: int, end: int) -> list[Box]:
    """One box around each line (or table cell) of page.text[start:end]."""
    boxes: list[Box] = []
    previous_end = -1
    for word_start, word_end, *box in page.words:
        if word_end <= start or word_start >= end:
            continue
        left, top, right, bottom = box
        # Words of the same line follow each other after one space. Cells have " | " between.
        same_line = word_start == previous_end + 1 and page.text[previous_end] == " "
        if boxes and same_line and top < boxes[-1][3] and bottom > boxes[-1][1]:
            last = boxes[-1]
            boxes[-1] = (
                min(last[0], left),
                min(last[1], top),
                max(last[2], right),
                max(last[3], bottom),
            )
        else:
            boxes.append((left, top, right, bottom))
        previous_end = word_end
    return boxes


# ---- Reading values out of text ----


@dataclass(frozen=True)
class Value:
    start: int
    end: int
    value: str  # in one fixed format per kind, so two spellings of a value compare equal


_UNIT = r"(?P<unit>crore|lakh|lac|million|billion)s?\b"
# "`" is how a rupee sign comes out of some older PDF fonts.
_MONEY = re.compile(
    rf"(?P<sign>₹|`|\brs\b\.?|\binr\b)?[\s|]*(?<![\d.,])(?P<number>{_NUMBER})"
    # A footnote mark can stand between the number and its unit: "₹2458.42* Lakhs"
    rf"(?:\s*(?P<dash>/-))?(?:[\s*#^@$]*{_UNIT})?",
    re.IGNORECASE,
)
_CELL = re.compile(rf"(?:^|(?<=\| ))(?P<number>{_NUMBER})(?=\s*(?:\||$))", re.MULTILINE)
_COUNT = re.compile(
    rf"(?<![\d.,/-])(?<!₹)(?<!₹\s)(?P<number>{_NUMBER})(?![.,]?\d)(?!\s*(?:%|/|{_UNIT}))",
    re.IGNORECASE,
)
_PERCENT = re.compile(rf"(?<![\d.,])(?P<number>{_NUMBER})\s*(?:%|per\s?cent)", re.IGNORECASE)
_SHARES = (
    rf"{_NUMBER}\s*(?:\([^)]*\)\s*)?(?:fully[\s-]+paid[\s-]*up\s+)?(?:new\s+)?(?:rights\s+)?"
    r"(?:equity\s+)?shares?\b"
)
# "1.8 equity shares of face value of Rs. 2/- each of … for every 10 equity shares". Between the
# two numbers there can't be another number of shares.
_RATIO = re.compile(
    rf"(?<![\d.,])(?=(?P<buys>{_NUMBER})){_SHARES}(?:(?!{_SHARES})[^|]){{0,260}}?"
    rf"\b(?:(?:for|out\s+of|against)\s+every|holding)\s*(?P<per>{_NUMBER})(?!\d|\.\d|\s*%)",
    re.IGNORECASE,
)
_MONTH = r"(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_DATES = (
    re.compile(rf"\b{_MONTH}\s+{_DAY}\s*,?\s*(?P<year>\d{{4}})\b", re.IGNORECASE),
    re.compile(rf"\b{_DAY}[\s-]+{_MONTH}[\s,-]*(?P<year>\d{{4}})\b", re.IGNORECASE),
    re.compile(r"\b(?P<day>\d{1,2})[/.-](?P<month>\d{1,2})[/.-](?P<year>\d{4})\b"),
)
# "their intention to participate", "their intention vide letters dated … of participating"
_INTENDS = r"(?:intention|intends?|intending|intended)\s+(?:vide\s[^.]{1,90}?\s)?"
_NO = re.compile(
    rf"{_INTENDS}(?:not\s+to|to\s+not|of\s+not)\s+(?:participat|tender)\w*"
    r"|\b(?:not|non|none)[\s-]+(?:be\s+)?participat\w*",
    re.IGNORECASE,
)
_YES = re.compile(
    rf"{_INTENDS}(?:to|of)\s+(?:and\s+may\s+)?(?:participat|tender)\w*", re.IGNORECASE
)
_DOUBT = re.compile(r"\b(?:not?|nor|neither|never|none|if|unless|whether)\b", re.IGNORECASE)


def read_values(kind: Kind, text: str, *, in_cell: bool = False) -> Iterator[Value]:
    """Every value of this kind in `text`, in order. With `in_cell`, a number that has a table cell
    to itself is an amount too, even without a rupee sign.
    """
    match kind:
        case "money":
            alone = {match.start("number") for match in _CELL.finditer(text)} if in_cell else set()
            for match in _MONEY.finditer(text):
                known = match["sign"] or match["dash"] or match["unit"]
                if known or match.start("number") in alone:
                    unit = _UNITS[match["unit"].lower()] if match["unit"] else 1
                    start = match.start() if known else match.start("number")
                    yield Value(start, match.end(), _plain(match["number"], unit))
        case "count":
            for match in _COUNT.finditer(text):
                yield Value(match.start(), match.end(), _plain(match["number"]))
        case "percent":
            for match in _PERCENT.finditer(text):
                yield Value(match.start(), match.end(), _plain(match["number"]))
        case "ratio":
            for match in _RATIO.finditer(text):
                ratio = f"{_plain(match['buys'])}/{_plain(match['per'])}"
                yield Value(match.start(), match.end(), ratio)
        case "date":
            yield from sorted(_dates(text), key=lambda found: found.start)
        case "yes_no":
            for match in _NO.finditer(text):
                yield Value(match.start(), match.end(), "no")
            for match in _YES.finditer(text):
                if not _DOUBT.search(text[: match.start()].rsplit(".")[-1]):
                    yield Value(match.start(), match.end(), "yes")
        case "name":
            raise ValueError("A name can't be recognised by its format.")


def _plain(number: str, unit: int = 1) -> str:
    """ "1,800.00" becomes "1800", and "18,000" crore becomes "180000000000"."""
    amount = f"{Decimal(number.replace(',', '')) * unit:f}"
    return amount.rstrip("0").rstrip(".") if "." in amount else amount


def _dates(text: str) -> Iterator[Value]:
    for pattern in _DATES:
        for match in pattern.finditer(text):
            month = match["month"].title()
            layout = "%d %m %Y" if month.isdigit() else "%d %b %Y"
            try:
                day = datetime.strptime(f"{match['day']} {month} {match['year']}", layout)
            except ValueError:  # such as 31 February
                continue
            yield Value(match.start(), match.end(), day.date().isoformat())


_DATE_EXTRAS = re.compile(r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|\W|\d", re.IGNORECASE)


# What another row of a schedule starts with.
_NEXT_ROW = re.compile(r"\b(?:last\s+)?date\s+(?:of|for|by)\b", re.IGNORECASE)


def _runs_together(asked: Field, text: str, start: int, first: Value, dates: list[Value]) -> bool:
    """Whether the PDF's text joins two rows or columns of a schedule, so `first`, the first date
    after the words that end at `start`, may belong to something else.
    """
    if _NEXT_ROW.search(text, start, first.start):  # "Offer closes Last date of … | date"
        return True
    in_cells = [1]  # how many dates there are, cell by cell, with nothing but dates between them
    last = first
    for found in dates:
        if found.start < last.end:
            continue
        between = text[last.end : found.start]
        if "\n" in between or _DATE_EXTRAS.sub("", between):
            break
        if "|" in between:
            in_cells.append(1)
        else:
            in_cells[-1] += 1
        last = found
    # The planned and the revised date can stand in one cell, but not if there are more cells.
    return max(in_cells) > 1 and (len(in_cells) > 1 or not asked.revised)


def _last_date(first: Value, in_quote: list[Value], quote: str) -> Value:
    """The last date of the same row: of a planned and a revised date, the revised one."""
    last = first
    for found in in_quote:
        between = quote[last.end : found.start]
        if found.start >= last.end and "\n" not in between and not _DATE_EXTRAS.sub("", between):
            last = found
    return last


def typed_value(asked: Field, text: str) -> str | None:
    """What a person typed, in the fixed format. None unless it is exactly one possible value."""
    kind = asked.kind
    text = " ".join(text.split())
    if kind == "name":
        return text or None
    if kind == "yes_no":
        return text.lower() if text.lower() in ("yes", "no") else None
    if kind == "date" and re.fullmatch(r"\d{4}-\d\d-\d\d", text):  # what a date input sends
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    if kind == "ratio":
        value = _claimed_value(kind, text) if _SHORT_RATIO.fullmatch(text) else None
        if not value:
            return None
        buys, per = (Decimal(part) for part in value.split("/"))
        if asked.swap:
            return value if 0 < buys <= 10**9 and 0 < per <= 10**9 else None
        return value if buys % 1 == per % 1 == 0 and 0 < buys <= per <= 10**9 else None
    text = _with_sign(kind, text)
    found = list(read_values(kind, text))
    if len(found) != 1 or (found[0].start, found[0].end) != (0, len(text)):
        return None
    value = found[0].value
    if kind == "date":
        return value
    if kind == "count" and "." in value:
        return None
    return value if 0 < Decimal(value) <= (100 if kind == "percent" else 10**15) else None


_SHORT_RATIO = re.compile(rf"({_NUMBER})\s*(?::|/|for every)\s*({_NUMBER})")


def _with_sign(kind: Kind, text: str) -> str:
    """People and the AI may leave out a sign: "1,800" for a price."""
    if re.fullmatch(_NUMBER, text):
        return {"money": f"₹{text}", "percent": f"{text}%"}.get(kind, text)
    return text


def _claimed_value(kind: Kind, claimed: str) -> str | None:
    """The AI's answer in the fixed format."""
    claimed = claimed.strip()
    if kind == "yes_no":
        return claimed.lower().rstrip(".")
    short = _SHORT_RATIO.fullmatch(claimed)
    if kind == "ratio" and short:
        return f"{_plain(short[1])}/{_plain(short[2])}"
    return next((found.value for found in read_values(kind, _with_sign(kind, claimed))), None)
