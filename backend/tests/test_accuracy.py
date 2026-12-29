"""The published results of real filings, worked out again from the AI's saved replies."""

from datetime import date

import pytest

from caace.accuracy import (
    Answers,
    Reading,
    compare,
    load_answers,
    load_readings,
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


# ---- The real filings ----


def test_every_answer_is_for_a_known_term():
    for name, answers in load_answers().items():
        assert set(answers.terms) == set(EVENTS[answers.event_type].fields), name


def test_only_filings_with_answers_were_read():
    _, _, readings = load_readings()
    assert set(readings) <= set(load_answers())


# Real mistakes, also shown on the Accuracy page: label, what CAACE says, the right value.
KNOWN_MISTAKES = {
    # The letter's definitions and its schedule give different dates.
    "bb-zee": [("Payment date", "2026-12-11", "2026-12-14")],
    # The letter's definitions and its table of prices give different prices.
    "oo-hittco": [("Price agreed with the sellers", "15.3", "14.5")],
    # One appointed date is for a merger, which CAACE took, and one for the demerger.
    "de-veranda": [("Appointed date", "2026-08-31", "2026-09-01")],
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
    assert all(terms_of(load_answers()[name], read) for name, read in readings.items())
