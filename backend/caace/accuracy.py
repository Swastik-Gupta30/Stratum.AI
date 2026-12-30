"""How well CAACE reads real filings, compared with separately prepared answers.

`accuracy/measure.py` saves what the AI said about each filing, with the lines around its quotes.
The results are worked out from that every time, by the same check that every filing goes through,
so they need neither the AI nor the PDFs. A change to the quote check shows up here at once. A
change to the prompts, the search or the models doesn't: for that, the filings have to be read
again.

`accuracy/compare_search.py` saves in search.json what each way to search found, and
`accuracy/measure_ask.py` saves in ask.json what CAACE answered to questions about new filings.
"""

import json
import re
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
    held_back: bool  # never used to change the search, the prompts or the checks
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
    # The first answers that the second look replaced. None: the first answers weren't saved.
    replaced: dict[str, tuple[str | None, str | None]] | None = None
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
    without_agents: dict[Verdict, int] | None  # the first answers, with the quote check only
    misses: list[Miss]


class Agents(BaseModel):
    """The same first answers, without and with the critic, the supervisor and the second look."""

    filings: int
    terms: int
    without_agents: dict[Verdict, int]
    with_agents: dict[Verdict, int]


class SearchWay(BaseModel):
    way: str
    found: int


class SearchStep(BaseModel):
    step: str
    first: int  # how often the best passage held the proof
    top_five: int  # and one of the best five, which is what the agent gets for a question


class NotFound(BaseModel):
    company: str
    labels: list[str]


class Search(BaseModel):
    """How often the passages that the AI would get hold the proof of a value."""

    measured_on: date
    filings: int
    terms: int
    ways: list[SearchWay]  # the first is the one that CAACE uses
    not_found: list[NotFound]  # by that one
    questions: list[SearchStep]  # each adds one thing, and the last is the one that CAACE uses


class Searched(BaseModel):
    terms: dict[str, list[str]]  # for each way: the terms whose proof the AI wouldn't get
    # For each way and term: the place of the first passage with the proof, for a question about it.
    questions: dict[str, dict[str, int | None]]


class SavedSearch(BaseModel):
    """See accuracy/search.json."""

    measured_on: date
    filings: dict[str, Searched]


class Total(BaseModel):
    filings: int
    terms: int
    counts: dict[Verdict, int]
    unsure_but_right: int
    not_read: list[str]  # companies whose filings have answers, but weren't read by the AI yet


class FairTest(BaseModel):
    """See accuracy/fair_test.json: what the code of that day made of filings that were new to it.
    Kept as it was, because the filings have been used to improve the code since then.
    """

    read_on: date
    filings: int
    terms: int
    counts: dict[Verdict, int]
    unsure_but_right: int


# right: the answer is shown, or nothing is, if the filing doesn't say it. unsure: what is shown
# has a doubt of the critic. missed: nothing is shown, or it failed. wrong: something else, or only
# a part of the answer, is shown.
class Asked(BaseModel):
    company: str
    question: str
    answer: str | None  # None: the filing doesn't say it
    verdict: Verdict
    shown: list[str]
    error: str | None


class Ask(BaseModel):
    """What CAACE answered to questions about filings that were new to it."""

    measured_on: date
    counts: dict[Verdict, int]
    questions: list[Asked]


class Accuracy(BaseModel):
    model: str
    critic: str
    last_fair_test: FairTest
    held_back: Total
    tuned: Total
    agents: Agents | None
    search: Search
    ask: Ask | None  # None until it was measured
    results: list[Result]


def load_answers() -> dict[str, Answers]:
    text = (FILES / "filings.json").read_text(encoding="utf-8")
    return TypeAdapter(dict[str, Answers]).validate_json(text)


def load_readings(file: str = "readings.json") -> tuple[str, str, dict[str, Reading]]:
    """The model, the critic's model, and the reading of each filing."""
    saved = json.loads((FILES / file).read_text(encoding="utf-8"))
    readings = TypeAdapter(dict[str, Reading]).validate_python(saved["filings"])
    return saved["model"], saved["critic"], readings


def load_search() -> SavedSearch:
    return SavedSearch.model_validate_json((FILES / "search.json").read_text(encoding="utf-8"))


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


def without_agents(reading: Reading) -> Reading:
    """The same reading before the critic and the second look."""
    first = {**reading.claims, **(reading.replaced or {})}
    return reading.model_copy(update={"claims": first, "doubts": {}, "replaced": None})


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
        without_agents=(
            None if reading.replaced is None else compare(given, without_agents(reading)).counts
        ),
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


def _agents(results: list[Result]) -> Agents | None:
    compared = [result for result in results if result.without_agents is not None]
    if not compared:
        return None
    before: Counter[Verdict] = Counter({"right": 0, "unsure": 0, "missed": 0, "wrong": 0})
    after = before.copy()
    for result in compared:
        before.update(result.without_agents)
        after.update(result.counts)
    return Agents(
        filings=len(compared),
        terms=after.total(),
        without_agents=dict(before),
        with_agents=dict(after),
    )


def _search(answers: dict[str, Answers]) -> Search:
    saved = load_search()
    asked = sum(1 for name in saved.filings for value in answers[name].terms.values() if value)
    missed: Counter[str] = Counter()
    places: dict[str, list[int | None]] = {}
    for searched in saved.filings.values():
        missed.update({way: len(names) for way, names in searched.terms.items()})
        for way, by_term in searched.questions.items():
            places.setdefault(way, []).extend(by_term.values())
    used = next(iter(missed))
    return Search(
        measured_on=saved.measured_on,
        filings=len(saved.filings),
        terms=asked,
        ways=[SearchWay(way=way, found=asked - number) for way, number in missed.items()],
        not_found=[
            NotFound(
                company=answers[name].company,
                labels=[
                    EVENTS[answers[name].event_type].fields[term].label
                    for term in searched.terms[used]
                ],
            )
            for name, searched in saved.filings.items()
            if searched.terms[used]
        ],
        questions=[
            SearchStep(
                step=way,
                first=sum(1 for place in found if place == 1),
                top_five=sum(1 for place in found if place and place <= 5),
            )
            for way, found in places.items()
        ],
    )


def judge(has: list[str] | None, points: list[dict[str, str | None]]) -> Verdict:
    """`has`: patterns that have to be in the statements or their quotes. None: no answer."""
    if not points:
        return "missed" if has else "right"

    def answers(shown: list[dict[str, str | None]]) -> bool:
        text = "\n".join(f"{point['text']}\n{point['quote']}" for point in shown)
        return has is not None and all(re.search(part, text, re.IGNORECASE) for part in has)

    certain = [point for point in points if not point["doubt"]]
    if answers(certain):
        return "right"
    return "unsure" if answers(points) or not certain else "wrong"


def _ask(answers: dict[str, Answers]) -> Ask | None:
    if not (FILES / "ask.json").exists():
        return None
    saved = json.loads((FILES / "ask.json").read_text(encoding="utf-8"))
    given = json.loads((FILES / "ask_questions.json").read_text(encoding="utf-8"))
    questions = []
    for name, replies in saved["filings"].items():
        for asked, reply in zip(given[name], replies, strict=True):
            points = reply.get("points", [])
            questions.append(
                Asked(
                    company=answers[name].company,
                    question=asked["question"],
                    answer=asked["answer"],
                    # A failure is one, even where nothing should be shown.
                    verdict="missed" if "error" in reply else judge(asked["has"], points),
                    shown=[point["text"] for point in points],
                    error=reply.get("error"),
                )
            )
    counts: Counter[Verdict] = Counter({"right": 0, "unsure": 0, "missed": 0, "wrong": 0})
    counts.update(asked.verdict for asked in questions)
    return Ask(measured_on=saved["measured_on"], counts=dict(counts), questions=questions)


@lru_cache
def measured(file: str = "readings.json") -> Accuracy:
    answers = load_answers()
    model, critic, readings = load_readings(file)
    results = [compare(answers[name], readings[name]) for name in answers if name in readings]
    not_read = [given for name, given in answers.items() if name not in readings]
    return Accuracy(
        model=model,
        critic=critic,
        last_fair_test=FairTest.model_validate_json(
            (FILES / "fair_test.json").read_text(encoding="utf-8")
        ),
        held_back=_total(True, results, not_read),
        tuned=_total(False, results, not_read),
        agents=_agents(results),
        search=_search(answers),
        ask=_ask(answers),
        results=results,
    )
