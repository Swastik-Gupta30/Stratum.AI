"""The published results of real filings, worked out again from the AI's saved replies."""

import json
from datetime import date

import pytest

from caace.accuracy import (
    FILES,
    Answers,
    Reading,
    compare,
    judge,
    load_answers,
    load_readings,
    load_search,
    measured,
    terms_of,
)
from caace.fields import EVENTS


def given(**terms) -> Answers:
    return Answers(
        company="A Limited",
        event_type="RIGHTS_ISSUE",
        held_back=True,
        url="https://example.com",
        sha256="",
        terms={"offer_price": "80", **terms},
    )


def reading(**changes) -> Reading:
    page = "Rights issue\nat an issue price of ₹ 80 per share\nClosing | June 1, 2027"
    facts = {
        "read_on": date(2026, 12, 30),
        "seconds": 1,
        "calls": 1,
        "tokens": 1,
        "pages": 1,
        "claims": dict.fromkeys(EVENTS["RIGHTS_ISSUE"].fields, (None, None))
        | {"offer_price": ("₹ 80", "issue price of ₹ 80 per share")},
        "lines": {4: page},
    }
    return Reading(**facts | changes)


def verdicts(answers: Answers, read: Reading) -> dict[str, int]:
    return {verdict: count for verdict, count in compare(answers, read).counts.items() if count}


def test_right_wrong_unsure_and_missed():
    assert verdicts(given(), reading()) == {"right": 1}
    assert verdicts(given(offer_price="81"), reading()) == {"wrong": 1}
    assert verdicts(given(offer_price=None), reading()) == {"wrong": 1}
    assert verdicts(given(offer_price=["81", "80"]), reading()) == {"right": 1}
    # Nothing found is right only if there is nothing to find.
    assert verdicts(given(record_date=None), reading()) == {"right": 2}
    assert verdicts(given(record_date="2027-06-01"), reading()) == {"right": 1, "missed": 1}


def test_a_right_value_with_a_doubt_still_needs_a_check():
    result = compare(given(), reading(doubts={"offer_price": "Not it."}))
    assert result.counts["unsure"] == 1 and result.misses[0].is_right


def test_a_filing_that_failed_has_nothing_right():
    failed = reading(failure="The AI's answer didn't have the expected format.", claims={})
    assert verdicts(given(record_date=None), failed) == {"missed": 2}


def test_the_same_reading_without_the_agents():
    page = "at a price of ₹ 80 per share\nThe price is ₹ 90"
    # The second look replaced a wrong price. Nothing is saved about other first answers.
    repaired = reading(
        claims=reading().claims | {"offer_price": ("₹ 80", "price of ₹ 80 per share")},
        replaced={"offer_price": ("₹ 90", "price is ₹ 90")},
        lines={4: page},
    )
    result = compare(given(), repaired)
    assert (result.counts["right"], result.without_agents) == (
        1,
        {"right": 0, "unsure": 0, "missed": 0, "wrong": 1},
    )
    # Without the critic there is no doubt either.
    doubted = compare(given(), reading(replaced={}, doubts={"offer_price": "Not it."}))
    assert doubted.counts["unsure"] == 1 and doubted.without_agents["right"] == 1
    assert compare(given(), reading()).without_agents is None  # the first answers weren't saved


# ---- The real filings ----


def test_every_answer_is_for_a_known_term():
    for name, answers in load_answers().items():
        assert set(answers.terms) == set(EVENTS[answers.event_type].fields), name


def test_only_filings_with_answers_were_read():
    _, _, readings = load_readings()
    assert set(readings) <= set(load_answers())


def test_the_search_was_scored_on_every_filing_used_while_building():
    answers, saved = load_answers(), load_search().filings
    assert set(saved) == {name for name, given in answers.items() if not given.held_back}
    questions = json.loads((FILES / "questions.json").read_text(encoding="utf-8"))
    for name, searched in saved.items():
        stated = {term for term, value in answers[name].terms.items() if value}
        assert len(searched.terms) == 4 and len(searched.questions) == 5, name
        assert all(set(missed) <= stated for missed in searched.terms.values()), name
        assert all(set(places) == stated for places in searched.questions.values()), name
        assert stated <= set(questions[answers[name].event_type])


def test_the_score_of_the_search():
    search, saved = measured().search, load_search().filings
    assert search.ways[0].way == "All three"
    for way in search.ways:
        assert way.found + sum(len(one.terms[way.way]) for one in saved.values()) == search.terms
    for step in search.questions:
        assert 0 < step.first <= step.top_five <= search.terms
    listed = sum(len(filing.labels) for filing in search.not_found)
    assert search.ways[0].found + listed == search.terms


# Real mistakes, also shown on the Accuracy page: label, what CAACE says, the right value.
KNOWN_MISTAKES: dict[str, list[tuple[str, str, str]]] = {
    # Two rows of the schedule run together in the PDF's text, so each quote has several dates.
    "oo-reliable": [
        ("Offer closes", "2026-09-11", "2026-08-28"),
        ("Payment date", "2026-09-21", "2026-09-11"),
    ],
}


@pytest.mark.parametrize("name", load_readings()[2])
def test_no_other_real_filing_has_a_wrong_value_marked_verified(name):
    result = compare(load_answers()[name], load_readings()[2][name])
    wrong = [(m.label, m.value, m.answer) for m in result.misses if m.verdict == "wrong"]
    assert wrong == KNOWN_MISTAKES.get(name, [])


async def test_the_page_gets_the_results(visitor):
    reply = await visitor.get("/api/accuracy")
    assert reply.json() == measured().model_dump(mode="json")
    found = measured()
    answers, readings = load_answers(), load_readings()[2]
    for total, held_back in ((found.held_back, True), (found.tuned, False)):
        group = {name for name, given in answers.items() if given.held_back == held_back}
        assert total.filings == len(group & set(readings))
        assert set(total.not_read) == {answers[name].company for name in group - set(readings)}
    fair = found.last_fair_test
    assert sum(fair.counts.values()) == fair.terms
    compared = [result for result in found.results if result.without_agents is not None]
    assert found.agents and found.agents.filings == len(compared)
    for verdict in ("right", "unsure", "missed", "wrong"):
        before = sum(result.without_agents[verdict] for result in compared)
        after = sum(result.counts[verdict] for result in compared)
        assert found.agents.without_agents[verdict] == before
        assert found.agents.with_agents[verdict] == after
    assert all(terms_of(load_answers()[name], read) for name, read in readings.items())


def test_answers_to_questions_are_judged_by_what_is_shown():
    def point(text: str, doubt: str | None = None) -> dict[str, str | None]:
        return {"text": text, "quote": "", "doubt": doubt}

    has = ["ICICI", "bank"]
    assert judge(has, [point("The bank is ICICI Bank.")]) == "right"
    assert judge(has, [point("It is icici."), point("That is a bank.")]) == "right"
    assert judge(has, [point("ICICI manages it.")]) == "wrong"
    assert judge(has, [point("The bank is ICICI Bank.", "Not said.")]) == "unsure"
    assert judge(has, [point("The offer closes in May."), point("ICICI Bank", "?")]) == "unsure"
    assert judge(has, []) == "missed"
    # Without an answer in the filing, showing nothing is right.
    assert judge(None, []) == "right"
    assert judge(None, [point("They earn a lot.")]) == "wrong"


def test_every_question_about_a_filing_has_an_answer_or_none():
    answers = load_answers()
    for name, asked in json.loads((FILES / "ask_questions.json").read_text("utf-8")).items():
        assert answers[name].event_type
        for one in asked:
            assert (one["answer"] is None) == (one["has"] is None) == (one["page"] is None)
            assert one["has"] is None or judge(one["has"], []) == "missed"
