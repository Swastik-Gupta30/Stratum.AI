"""Correcting, approving and rejecting, from the upload to the report."""

import asyncio
import json
import os
import signal
import subprocess
import threading
import time
from decimal import Decimal
from http.server import ThreadingHTTPServer

import httpx
import psycopg
import pytest

from caace.fields import BUYBACK
from caace.report import plain_summary, why_unusable
from tests import fake_groq
from tests.test_filings import details, good_answer, upload, work

# Three specialists, the critic, and the supervisor, who leaves both open terms to a person.
ANSWERED = [good_answer] * 5


def terms_of(filing: dict) -> dict[str, dict]:
    return {term["name"]: term for group in filing["groups"] for term in group["terms"]}


@pytest.fixture
async def filing(api, groq_replies) -> dict:
    """The made-up letter, read and ready for review. One term needs a check, one isn't there."""
    filing_id = (await upload(api)).json()["id"]
    groq_replies += ANSWERED
    await work()
    found = await details(api, filing_id)
    assert found["status"] == "IN_REVIEW"
    return found


async def correct(client, filing, name, value, reason="Page 1 says so") -> httpx.Response:
    return await client.put(
        f"/api/filings/{filing['id']}/terms/{name}",
        json={"version": filing["version"], "value": value, "reason": reason},
    )


async def outcome(client, filing, **investor) -> dict:
    investor = filing["example_investor"] | investor
    return (await client.post(f"/api/filings/{filing['id']}/outcome", json=investor)).json()


async def approve(client, filing, **investor) -> httpx.Response:
    investor = filing["example_investor"] | investor
    return await client.post(
        f"/api/filings/{filing['id']}/approve",
        json={"version": filing["version"], "investor": investor},
    )


async def ready(client, filing) -> dict:
    """Settle the two open terms."""
    filing = (await correct(client, filing, "size_percent", "9.72")).json()
    return (await correct(client, filing, "record_price", "₹ 500")).json()


async def test_the_outcome_of_a_filing_is_the_hand_worked_one(api, filing):
    filing = await ready(api, filing)
    investor = {
        "shares_held": "330",
        "purchase_price": "400",
        "purchase_date": "2027-01-04",
        "market_price": "600",
    }
    found = await outcome(api, filing, **investor)
    assert (found["problems"], found["investor"]["shares_held"]) == ([], "330")
    result = found["result"]
    # 330 shares at 500 are worth 1,65,000: a small shareholder. 330 x 4 / 33 = 40 accepted.
    assert (result["category"], result["accepted_shares"]) == ("small", 40)
    # Paid in March 2027: capital gains. Tender: 40 x 640 = 25,600, gain 9,600, 20% + 4% cess.
    assert result["tender"]["total_tax"] == "1996.80"
    # Sell: 40 x 600 = 24,000, gain 8,000.
    assert result["sell"]["total_tax"] == "1664.00"
    assert Decimal(result["gain_after_tax"]) == Decimal("1267.20")
    assert {check["id"]: check["result"] for check in found["checks"]}["BUYBACK-SIZE"] == "pass"

    # Two of these depend on the investor alone, and a bad one is named.
    bad = await outcome(api, filing, shares_held="1.5", market_price="")
    assert bad["result"] is None
    assert {p["field"]: p["missing"] for p in bad["problems"]} == {
        "shares_held": False,
        "market_price": True,
    }


async def test_unproven_values_never_enter_the_maths(api, filing):
    found = await outcome(api, filing)
    assert found["result"] is None
    problems = {p["field"]: (p["label"], p["message"]) for p in found["problems"]}
    assert problems["record_price"] == (
        "Price on the record date",
        "The filing doesn't give this.",
    )
    checks = {check["id"]: check for check in found["checks"]}  # these don't need the price
    assert checks["BUYBACK-SIZE"]["result"] == "not_checked"  # its value needs a check first
    assert checks["BUYBACK-WINDOW"]["result"] != "not_checked"


async def test_a_value_that_needs_a_check_is_not_used(api, filing, db):
    """The AI can find a value without proving that it is the right one."""
    filing = await ready(api, filing)
    db.execute(
        "UPDATE terms SET status = 'NEEDS_CHECK', note = 'Several values' WHERE name = 'offer_price'"
    )
    found = await outcome(api, filing)
    assert found["result"] is None
    assert [(p["field"], p["message"]) for p in found["problems"]] == [
        ("offer_price", "Needs a check first.")
    ]


async def test_a_correction_changes_the_outcome_and_stays(api, as_role, filing, db):
    filing = await ready(api, filing)
    before = (await outcome(api, filing))["result"]
    analyst = await as_role("ANALYST")
    reply = await correct(analyst, filing, "offer_price", "Rs. 700", "  The price was raised ")
    assert reply.status_code == 200
    after = (await outcome(api, filing))["result"]
    shares = before["accepted_shares"]
    assert Decimal(after["tender"]["received"]) == 700 * shares
    assert Decimal(before["tender"]["received"]) == 640 * shares

    now = await details(api, filing["id"])
    assert now == reply.json()
    term = terms_of(now)["offer_price"]
    assert (term["status"], term["value"], term["page"]) == ("CORRECTED", "700", 1)
    assert term["correction"]["by"] == "Asha Analyst"
    newest = now["history"][0]
    assert (newest["action"], newest["by"], newest["label"]) == (
        "CORRECTED",
        "Asha Analyst",
        "Buyback price",
    )
    assert (newest["old_value"], newest["new_value"], newest["reason"]) == (
        "640",
        "700",
        "The price was raised",
    )
    # What was read from the PDF is untouched.
    read = "SELECT status, value FROM terms WHERE name = 'offer_price'"
    assert db.execute(read).fetchone() == ("VERIFIED", "640")

    # A second correction wins over the first, and both stay in the history.
    again = (await correct(analyst, now, "offer_price", "690")).json()
    assert terms_of(again)["offer_price"]["value"] == "690"
    assert [e["old_value"] for e in again["history"] if e["label"] == "Buyback price"] == [
        "700",
        "640",
    ]


async def test_reading_again_never_undoes_a_correction(api, filing, db):
    from caace import jobs

    filing = await ready(api, filing)
    await jobs.run_workflow.func(filing["id"])  # as if a lost job came back late
    assert await details(api, filing["id"]) == filing


@pytest.mark.parametrize(
    ("name", "typed", "value"),
    [
        ("offer_price", "₹1,800.50", "1800.5"),
        ("offer_size", "18,000 crore", "180000000000"),
        ("max_shares", "10,00,000", "1000000"),
        ("size_percent", "24.31%", "24.31"),
        ("record_date", "2027-03-08", "2027-03-08"),
        ("small_ratio", "2/11", "2/11"),
        ("promoters_participate", "yes", "yes"),
        ("company_name", "  Banyan  Mills Ltd ", "Banyan Mills Ltd"),
        ("record_date", None, None),  # the filing doesn't state it
    ],
)
async def test_what_can_be_typed(api, filing, name, typed, value):
    reply = await correct(api, filing, name, typed)
    assert reply.status_code == 200, reply.text
    term = terms_of(reply.json())[name]
    assert (term["status"], term["value"]) == ("CORRECTED", value)
    if name == "company_name":
        assert reply.json()["company_name"] == value


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("offer_price", "about 1800"),
        ("offer_price", "1800 or 1900"),
        ("offer_price", "-5"),
        ("offer_price", "0"),
        ("offer_price", ""),
        ("max_shares", "1.5"),
        ("size_percent", "101"),
        ("record_date", "2027-02-30"),
        ("record_date", "soon"),
        ("small_ratio", "11/2"),
        ("small_ratio", "0/5"),
        ("small_ratio", "2"),
        ("promoters_participate", "maybe"),
        ("company_name", " "),
        ("offer_price", "640"),  # already the value
    ],
)
async def test_what_cannot_be_typed(api, filing, name, typed):
    reply = await correct(api, filing, name, typed)
    assert reply.status_code == 422
    assert await details(api, filing["id"]) == filing


async def test_a_correction_needs_a_reason_and_a_known_term(api, filing):
    assert (await correct(api, filing, "offer_price", "650", " ")).status_code == 422
    assert (await correct(api, filing, "nonsense", "650")).status_code == 404
    assert await details(api, filing["id"]) == filing


async def test_two_people_cannot_overwrite_each_other(api, as_role, filing):
    analyst = await as_role("ANALYST")
    replies = await asyncio.gather(
        correct(analyst, filing, "offer_price", "650"), correct(api, filing, "offer_price", "660")
    )
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    refused = next(reply for reply in replies if reply.status_code == 409)
    assert "Someone else changed this filing" in refused.json()["detail"]
    now = await details(api, filing["id"])
    assert [event["action"] for event in now["history"]].count("CORRECTED") == 1

    # Nor can something be approved that the approver hasn't seen.
    seen = await ready(api, now)
    await correct(analyst, seen, "offer_price", "670")
    assert (await approve(api, seen)).status_code == 409
    assert (await details(api, filing["id"]))["status"] == "IN_REVIEW"


async def test_approving_twice_makes_one_report(api, filing, db, groq_replies):
    filing = await ready(api, filing)
    replies = await asyncio.gather(*[approve(api, filing) for _ in range(4)])
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409, 409]
    groq_replies += [good_answer]  # a second report would need a second reply
    await work()
    done = await details(api, filing["id"])
    assert done["status"] == "COMPLETED"
    assert [event["action"] for event in done["history"]][:2] == ["REPORTED", "APPROVED"]
    assert (await approve(api, done)).json()["detail"] == "This filing is already approved."
    assert db.execute("SELECT count(*) FROM reports").fetchone() == (1,)


async def test_the_report_has_the_approved_values_and_the_notes(api, as_role, filing, groq_replies):
    filing = await ready(api, filing)
    filing = (await correct(api, filing, "offer_price", "700")).json()
    analyst = await as_role("ANALYST")
    filing = (
        await analyst.put(
            f"/api/filings/{filing['id']}/notes",
            json={"version": filing["version"], "notes": " Ask about the promoters. "},
        )
    ).json()
    assert filing["notes"] == "Ask about the promoters."
    expected = await outcome(api, filing)
    assert (await approve(api, filing)).status_code == 200

    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["messages"][1]["content"])
        return good_answer(request)

    groq_replies += [answer]
    await work()
    report = (await details(api, filing["id"]))["report"]
    assert report["approved_by"] == "Asha Approver"
    assert report["notes"] == "Ask about the promoters."
    assert report["groups"] == filing["groups"]
    assert report["outcome"] == expected
    assert (report["summary"], report["summary_note"]) == (fake_groq.SUMMARY, None)
    assert "[offer_price] is the Buyback price: 700" in asked[0]
    assert "promoters." not in asked[0]  # the notes aren't sent to the AI


@pytest.mark.parametrize(
    ("reply", "note"),
    [
        (httpx.Response(429), "The Groq usage limit is reached."),
        (
            httpx.Response(
                200, json=fake_groq.completion('{"text": "It pays 641 for each share."}')
            ),
            "a number that isn't an approved value",
        ),
    ],
)
async def test_a_summary_that_cannot_be_used_is_replaced(api, filing, groq_replies, reply, note):
    await approve(api, await ready(api, filing))
    groq_replies += [reply] * 2  # it may try twice
    await work()
    done = await details(api, filing["id"])
    assert done["status"] == "COMPLETED"
    assert note in done["report"]["summary_note"]
    assert "641" not in done["report"]["summary"]
    assert done["report"]["summary"].startswith("[company_name] offers to buy back")


KNOWN = {"offer_price", "company_name", "record_date"}


@pytest.mark.parametrize(
    "text",
    [
        "Pays 640.",
        "Pays ₹[offer_price].",
        "Pays [offer_price] rupees.",
        "Pays six hundred for each.",
        "Pays twenty-five more.",
        "Closes on the 5th.",
        "Pays ٥ each.",
        "Pays [offer_size].",  # not in this report
        "Pays [offer_price",
        "",
        "word " * 300,
    ],
)
def test_the_number_check_refuses(text):
    assert why_unusable(text, KNOWN)


def test_the_number_check_accepts():
    good = "[company_name] often pays [offer_price] to those who own shares on [record_date]."
    assert why_unusable(good, KNOWN) is None


@pytest.mark.parametrize("more", [set(), {"max_shares"}, set(fake_groq.TERMS)])
def test_the_plain_summary_passes_its_own_check(more):
    known = {"company_name", "offer_price"} | more
    assert why_unusable(plain_summary(BUYBACK, known), known) is None


async def test_nothing_is_approved_while_a_term_needs_a_check(api, filing):
    reply = await approve(api, filing)
    assert reply.status_code == 409
    assert reply.json()["detail"].endswith("still need a check: Share of capital and reserves.")
    # The filing doesn't state the price on the record date. The report then says so.
    filing = (await correct(api, filing, "size_percent", None)).json()
    reply = await approve(api, filing)
    assert reply.status_code == 200
    report = reply.json()["report"]
    assert report["outcome"]["result"] is None
    assert "record_price" in {problem["field"] for problem in report["outcome"]["problems"]}


async def test_a_report_needs_a_company_and_a_price(api, filing):
    filing = (await correct(api, filing, "size_percent", None)).json()
    filing = (await correct(api, filing, "offer_price", None)).json()
    assert "at least the company" in (await approve(api, filing)).json()["detail"]


async def test_a_report_needs_a_sensible_investor(api, filing):
    filing = await ready(api, filing)
    for investor in ({"shares_held": "1.5"}, {"market_price": ""}):
        reply = await approve(api, filing, **investor)
        assert "investor's values" in reply.json()["detail"]
    assert await details(api, filing["id"]) == filing


async def test_rejecting(api, filing):
    url = f"/api/filings/{filing['id']}/reject"
    assert (
        await api.post(url, json={"version": filing["version"], "reason": ""})
    ).status_code == 422
    body = {"version": filing["version"], "reason": "Not a buyback"}
    done = (await api.post(url, json=body)).json()
    assert (done["status"], done["report"]) == ("REJECTED", None)
    assert (done["history"][0]["action"], done["history"][0]["reason"]) == (
        "REJECTED",
        "Not a buyback",
    )
    assert (await api.post(url, json=body)).json()["detail"] == "This filing is already rejected."
    assert (await correct(api, done, "offer_price", "1")).status_code == 409
    assert (await approve(api, done)).status_code == 409


def test_the_history_is_permanent(filing, db):
    for change in ("UPDATE history SET reason = 'x'", "DELETE FROM history"):
        with pytest.raises(psycopg.errors.RaiseException):
            db.execute(change)
    with pytest.raises(psycopg.errors.CheckViolation):  # nobody named
        db.execute(
            "INSERT INTO history (filing_id, action) VALUES (%s, 'APPROVED')", [filing["id"]]
        )


async def test_a_report_that_failed_is_written_on_retry(api, filing, monkeypatch, groq_replies):
    await approve(api, await ready(api, filing))
    with monkeypatch.context() as patch:
        patch.setattr("caace.report.plain_summary", lambda _: 1 / 0)
        groq_replies += [httpx.Response(429)]
        await work()
    failed = await details(api, filing["id"])
    assert failed["status"] == "FAILED"
    assert (await api.post(f"/api/filings/{filing['id']}/retry")).status_code == 202
    assert (await details(api, filing["id"]))["status"] == "FINALISING"  # it isn't read again
    groq_replies += [good_answer]
    await work()
    done = await details(api, filing["id"])
    assert (done["status"], done["report"]["summary"]) == ("COMPLETED", fake_groq.SUMMARY)


# ---- A killed worker ----


@pytest.fixture
def slow_groq():
    """A real server whose first answer never comes. `asked` is set once it got the question."""
    asked, let_go = threading.Event(), threading.Event()

    class Handler(fake_groq.Handler):
        def do_POST(self) -> None:
            if not asked.is_set():
                asked.set()
                let_go.wait(60)
            else:
                super().do_POST()

        def log_message(self, *_) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield asked, f"http://127.0.0.1:{server.server_port}"
    let_go.set()
    server.shutdown()


def kill_worker_during_ai_call(asked: threading.Event, groq_url: str) -> None:
    worker = subprocess.Popen(
        ["procrastinate", "--app=caace.jobs.app", "worker"],
        env={**os.environ, "GROQ_BASE_URL": groq_url},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert asked.wait(60)
    finally:
        worker.send_signal(signal.SIGKILL)
        worker.wait()


async def recover(db) -> None:
    from caace import jobs

    db.execute("UPDATE procrastinate_workers SET last_heartbeat = now() - interval '31 seconds'")
    async with jobs.app.open_async():
        await jobs.recover_lost_jobs.func(0)


async def test_killing_the_worker_loses_nothing(api, db, slow_groq, groq_replies):
    filing_id = (await upload(api)).json()["id"]
    await asyncio.to_thread(kill_worker_during_ai_call, *slow_groq)
    assert (await details(api, filing_id))["status"] == "EXTRACTING"
    groq_replies += ANSWERED
    await work()  # a new worker alone doesn't touch the lost job
    assert (await details(api, filing_id))["status"] == "EXTRACTING"

    await recover(db)
    await work()
    filing = await details(api, filing_id)
    assert filing["status"] == "IN_REVIEW"
    assert [event["action"] for event in filing["history"]] == ["READ", "UPLOADED"]


async def test_killing_the_worker_while_it_writes_the_report(
    api, db, filing, slow_groq, groq_replies
):
    await approve(api, await ready(api, filing))
    await asyncio.to_thread(kill_worker_during_ai_call, *slow_groq)
    assert (await details(api, filing["id"]))["status"] == "FINALISING"
    groq_replies += [good_answer]
    await recover(db)
    await work()
    done = await details(api, filing["id"])
    assert (done["status"], done["report"]["summary"]) == ("COMPLETED", fake_groq.SUMMARY)


async def test_a_job_that_keeps_killing_its_worker_is_given_up(api, db):
    filing_id = (await upload(api)).json()["id"]
    for attempts, status in [(0, "PARSING"), (1, "PARSING"), (2, "FAILED")]:
        db.execute("UPDATE filings SET status = 'PARSING'")
        db.execute(
            "UPDATE procrastinate_jobs SET status = 'doing' WHERE task_name = 'run_workflow'"
        )
        assert db.execute(
            "SELECT attempts FROM procrastinate_jobs WHERE task_name = 'run_workflow'"
        ).fetchone() == (attempts,)
        await recover(db)
        assert (await details(api, filing_id))["status"] == status
    assert "stopped 3 times" in (await details(api, filing_id))["failure_reason"]


async def test_a_running_job_is_left_alone(api, db):
    await upload(api)
    db.execute("INSERT INTO procrastinate_workers DEFAULT VALUES")
    db.execute(
        """UPDATE procrastinate_jobs SET status = 'doing',
           worker_id = (SELECT id FROM procrastinate_workers)"""
    )
    from caace import jobs

    async with jobs.app.open_async():
        await jobs.recover_lost_jobs.func(int(time.time()))
    assert db.execute("SELECT status, attempts FROM procrastinate_jobs").fetchone() == ("doing", 0)
