"""How well CAACE reads real filings, compared with separately prepared answers.

`accuracy/measure.py` saves what the AI said about each filing, with the lines around its quotes.
The results are worked out from that every time, by the same check that every filing goes through.
So they always belong to this version of the code, and need neither the AI nor the PDFs.
"""

import json
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from caace.fields import EVENTS, Field
from caace.pdf import Page
from caace.verify import Term, assess, typed_value

FILES = Path(__file__).parents[1] / "accuracy"


class Answers(BaseModel):
    """A real filing and the right values of its terms. See accuracy/filings.json."""

    company: str
    event_type: str
    held_back: bool  # never used while the search, the prompts or the checks were changed
    url: str
    sha256: str
    # None: the filing doesn't say it. A list: the filing gives it in more than one way.
    terms: dict[str, str | list[str] | None]


class Reading(BaseModel):
    """What the AI said about a filing. See accuracy/readings.json."""

    read_on: date
    seconds: int  # most of it is waiting for the limit per minute of Groq's free plan
    calls: int
    tokens: int
    pages: int
    failure: str | None = None
    # The quota ran out before the agents' second look. measure.py doesn't save such readings
    # any more; the one that has this stays, because leaving it out would hide its mistake.
    cut_short: bool = False
    claims: dict[str, tuple[str | None, str | None]] = {}  # value and quote
    doubts: dict[str, str] = {}
    lines: dict[int, str] = {}  # of each page that has a quote, the lines around it


# right: Verified, or rightly not found. unsure: a person has to look. wrong: Verified, but wrong.
Verdict = Literal["right", "unsure", "missed", "wrong"]


class Miss(BaseModel):
    """A term that isn't right."""

    label: str
    verdict: Verdict
    kind: str
    value: str | None  # in a fixed format, or None if it isn't clear
    written: str | None  # as the AI gave it
    answer: str | None
    is_right: bool  # the value is, although CAACE wasn't sure
    note: str | None


class Result(BaseModel):
    company: str
    event_type: str
    held_back: bool
    url: str
    pages: int
    read_on: date
    seconds: int
    calls: int
    tokens: int
    failure: str | None
    cut_short: bool
    counts: dict[Verdict, int]
    misses: list[Miss]


class Total(BaseModel):
    filings: int
    terms: int
    counts: dict[Verdict, int]
    unsure_but_right: int
    not_read: list[str]  # companies whose filings have answers, but weren't read by the AI yet


class Accuracy(BaseModel):
    model: str
    critic: str
    held_back: Total
    tuned: Total
    results: list[Result]


def load_answers() -> dict[str, Answers]:
    text = (FILES / "filings.json").read_text(encoding="utf-8")
    return TypeAdapter(dict[str, Answers]).validate_json(text)


def load_readings(file: str = "readings.json") -> tuple[str, str, dict[str, Reading]]:
    """The model, the critic's model, and the reading of each filing."""
    saved = json.loads((FILES / file).read_text(encoding="utf-8"))
    readings = TypeAdapter(dict[str, Reading]).validate_python(saved["filings"])
    return saved["model"], saved["critic"], readings


def page_of(number: int, text: str) -> Page:
    """A page without places on paper, which don't matter here."""
    words, end = [], 0
    for word in text.split():
        start = text.index(word, end)
        end = start + len(word)
        words.append((start, end, 0.0, 0.0, 1.0, 1.0))
    return Page(number, text, words)


def terms_of(given: Answers, reading: Reading) -> list[Term]:
    """The terms as people would see them."""
    pages = [page_of(number, text) for number, text in reading.lines.items()]
    return assess(EVENTS[given.event_type], reading.claims, reading.doubts, pages)


def _same(value: str | None, answer: str | list[str] | None) -> bool:
    answers = answer if isinstance(answer, list) else [answer]
    return (value or "").casefold() in [(text or "").casefold() for text in answers]


def _is_right(asked: Field, term: Term, answer: str | list[str] | None) -> bool:
    """Whether the value is right although it isn't proven. It may still be as the AI wrote it."""
    value = term.value or (typed_value(asked, term.written) if term.written else None)
    return value is not None and _same(value, answer)


def compare(given: Answers, reading: Reading) -> Result:
    counts: Counter[Verdict] = Counter({"right": 0, "unsure": 0, "missed": 0, "wrong": 0})
    misses = []
    fields = EVENTS[given.event_type].fields
    terms = {} if reading.failure else {term.name: term for term in terms_of(given, reading)}
    for name, answer in given.terms.items():
        term = terms.get(name) or Term(name, "NOT_FOUND")
        same = _same(term.value, answer)
        verdict: Verdict
        if term.status == "NEEDS_CHECK":
            verdict = "unsure"
        elif same and not reading.failure:
            verdict = "right"
        else:
            verdict = "wrong" if term.status == "VERIFIED" else "missed"
        counts[verdict] += 1
        if verdict != "right":
            misses.append(
                Miss(
                    label=fields[name].label,
                    verdict=verdict,
                    kind=fields[name].kind,
                    value=term.value,
                    written=term.written,
                    answer=answer[0] if isinstance(answer, list) else answer,
                    is_right=_is_right(fields[name], term, answer),
                    note=term.note,
                )
            )
    return Result(
        **given.model_dump(include={"company", "event_type", "held_back", "url"}),
        **reading.model_dump(
            include={"pages", "read_on", "seconds", "calls", "tokens", "failure", "cut_short"}
        ),
        counts=dict(counts),
        misses=misses,
    )


def _total(held_back: bool, every: list[Result], not_read: list[Answers]) -> Total:
    results = [result for result in every if result.held_back == held_back]
    counts: Counter[Verdict] = Counter({"right": 0, "unsure": 0, "missed": 0, "wrong": 0})
    for result in results:
        counts.update(result.counts)
    return Total(
        filings=len(results),
        terms=sum(counts.values()),
        counts=dict(counts),
        unsure_but_right=sum(miss.is_right for result in results for miss in result.misses),
        not_read=[given.company for given in not_read if given.held_back == held_back],
    )


@lru_cache
def measured(file: str = "readings.json") -> Accuracy:
    answers = load_answers()
    model, critic, readings = load_readings(file)
    results = [compare(answers[name], readings[name]) for name in answers if name in readings]
    not_read = [given for name, given in answers.items() if name not in readings]
    return Accuracy(
        model=model,
        critic=critic,
        held_back=_total(True, results, not_read),
        tuned=_total(False, results, not_read),
        results=results,
    )
