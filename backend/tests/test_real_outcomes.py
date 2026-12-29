"""SEBI checks and calculations for every real filing, from its reference answers.

A change in a rule or a calculation shows up here as a change for filings that really exist.
If it is meant to be, write the new results and look at the difference before committing:

    docker compose run --rm -e UPDATE=1 -v ./backend:/app test pytest tests/test_real_outcomes.py
"""

import json
import os
from datetime import date

import pytest

from caace.accuracy import FILES, Answers, load_answers
from caace.fields import EVENTS
from caace.review import FilingTerm, TermGroup, example_investor, work_out

FILE = FILES / "outcomes.json"
TODAY = date(2026, 12, 30)


def outcome(given: Answers) -> dict[str, object]:
    event = EVENTS[given.event_type]
    groups = []
    for group in event.groups:
        terms = []
        for field in group.fields:
            answer = given.terms[field.name]
            value = answer[0] if isinstance(answer, list) else answer
            terms.append(
                FilingTerm(
                    name=field.name,
                    label=field.label,
                    kind=field.kind,
                    status="VERIFIED" if value else "NOT_FOUND",
                    value=value,
                    written=None,
                    quote=None,
                    page=None,
                    quote_boxes=[],
                    value_boxes=[],
                    note=None,
                    correction=None,
                )
            )
        groups.append(TermGroup(title=group.title, terms=terms))
    found = work_out(event, groups, example_investor(event, groups), TODAY).model_dump(mode="json")
    if found["result"]:
        found["result"].pop("checks", None)  # the same as `checks`
    found["checks"] = {check["id"]: [check["result"], check["reason"]] for check in found["checks"]}
    return found


def test_write_the_results_if_asked():
    if os.environ.get("UPDATE"):
        found = {name: outcome(given) for name, given in load_answers().items()}
        text = json.dumps(found, ensure_ascii=False, indent=1)
        FILE.write_text(text + "\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize("name", load_answers())
def test_a_real_filing_has_the_same_outcome_as_before(name):
    saved = json.loads(FILE.read_text(encoding="utf-8"))
    assert outcome(load_answers()[name]) == saved[name]
