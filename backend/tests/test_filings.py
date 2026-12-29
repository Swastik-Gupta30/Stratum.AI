"""Uploading a filing and reading it, with everything real except the AI."""

import json
import re
from pathlib import Path

import httpx
import psycopg
import pypdfium2
import pytest

from caace import filings, pdf
from caace.buyback import BuybackInput
from caace.fields import BUYBACK
from tests import fake_groq
from tests.pdfs import make_pdf

LETTER = (Path(__file__).parent / "files" / "letter.pdf").read_bytes()
AI_DOWN = httpx.Response(401)
UNUSABLE = httpx.Response(400, json={"error": {"code": "json_validate_failed"}})


def good_answer(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=fake_groq.answer(json.loads(request.content)))


async def upload(api, content: bytes = LETTER, name: str = "letter.pdf") -> httpx.Response:
    return await api.post("/api/filings", files={"file": (name, content, "application/pdf")})


async def work() -> None:
    """Run every queued job, as the worker container does."""
    from caace import jobs  # it reads the settings, which conftest.py changes first

    async with jobs.app.open_async():
        await jobs.app.run_worker_async(wait=False, install_signal_handlers=False)


def text_under(term: dict, boxes: str) -> str:
    """What another PDF library finds in the marked places, without spaces."""
    page = pypdfium2.PdfDocument(LETTER)[term["page"] - 1]
    width, height = page.get_size()
    found = [
        page.get_textpage().get_text_bounded(
            left * width, height - bottom * height, right * width, height - top * height
        )
        for left, top, right, bottom in term[boxes]
    ]
    return re.sub(r"[\s|]", "", "".join(found))


async def details(api, filing_id: str) -> dict:
    reply = await api.get(f"/api/filings/{filing_id}")
    assert reply.status_code == 200
    return reply.json()


async def test_a_filing_is_read_with_five_ai_calls(api, db, groq_replies, monkeypatch):
    steps = []
    show_step = filings.show_step

    async def record(connection, filing_id, status):
        steps.append(status)
        await show_step(connection, filing_id, status)

    monkeypatch.setattr(filings, "show_step", record)
    reply = await upload(api)
    assert reply.status_code == 201
    filing = await details(api, reply.json()["id"])
    assert (filing["status"], filing["page_count"], filing["groups"]) == ("QUEUED", 3, [])

    groq_replies += [good_answer] * 5  # another call would fail
    await work()
    assert groq_replies == []
    assert steps == ["PARSING", *["EXTRACTING"] * 3, "CHECKING"]

    filing = await details(api, filing["id"])
    assert (filing["status"], filing["failure_reason"]) == ("IN_REVIEW", None)
    assert filing["company_name"] == "Banyan Looms Limited"
    terms = {term["name"]: term for group in filing["groups"] for term in group["terms"]}
    assert list(terms) == list(BUYBACK.fields)
    assert {
        name: term["value"] for name, term in terms.items() if term["status"] == "VERIFIED"
    } == {
        "company_name": "Banyan Looms Limited",
        "offer_price": "640",
        "max_shares": "1250000",
        "offer_size": "800000000",
        "record_date": "2027-03-09",
        "letter_date": "2027-03-11",
        "open_date": "2027-03-15",
        "close_date": "2027-03-19",
        "payment_date": "2027-03-30",
        "small_ratio": "4/33",
        "general_ratio": "7/250",
        "promoters_participate": "no",
    }
    # The fake AI made this one up, and couldn't find that one.
    assert terms["size_percent"]["status"] == "NEEDS_CHECK"
    assert terms["size_percent"]["note"] == "The AI's quote isn't in the filing."
    assert terms["record_price"]["status"] == "NOT_FOUND"
    assert terms["open_date"]["page"] == 2
    for term in terms.values():
        if term["status"] == "VERIFIED":
            assert text_under(term, "value_boxes") == "".join(term["written"].split())
            assert text_under(term, "quote_boxes") == re.sub(r"[\s|]", "", term["quote"])


async def test_a_failure_shows_its_reason_and_retry_continues(api, db, groq_replies, monkeypatch):
    filing_id = (await upload(api)).json()["id"]
    groq_replies += [good_answer, AI_DOWN]
    await work()
    filing = await details(api, filing_id)
    assert filing["status"] == "FAILED"
    assert "GROQ_API_KEY" in filing["failure_reason"]
    assert filing["groups"] == []

    async def unexpected(_):
        raise AssertionError("The PDF was read a second time")

    monkeypatch.setattr(filings, "read_pages", unexpected)
    assert (await api.post(f"/api/filings/{filing_id}/retry")).status_code == 202
    assert (await details(api, filing_id))["status"] == "QUEUED"
    assert (await api.post(f"/api/filings/{filing_id}/retry")).status_code == 409  # only once
    groq_replies += [good_answer] * 4  # the first answer was saved
    await work()
    assert (await details(api, filing_id))["status"] == "IN_REVIEW"


async def test_one_unusable_answer_does_not_end_the_reading(api, db, groq_replies):
    filing_id = (await upload(api)).json()["id"]
    groq_replies += [UNUSABLE] + [good_answer] * 5
    await work()
    assert (await details(api, filing_id))["status"] == "IN_REVIEW"
    assert groq_replies == []


async def test_two_unusable_answers_do(api, db, groq_replies):
    filing_id = (await upload(api)).json()["id"]
    groq_replies += [UNUSABLE] * 2
    await work()
    filing = await details(api, filing_id)
    assert filing["status"] == "FAILED" and "expected format" in filing["failure_reason"]


async def test_a_pdf_that_cannot_be_read_fails_with_the_reason(api, db, monkeypatch):
    async def broken(_):
        raise pdf.PdfError("This PDF made the reader crash.")

    monkeypatch.setattr(filings, "read_pages", broken)
    filing_id = (await upload(api)).json()["id"]
    await work()
    filing = await details(api, filing_id)
    assert (filing["status"], filing["failure_reason"]) == (
        "FAILED",
        "This PDF made the reader crash.",
    )


async def test_a_bug_never_leaves_a_filing_hanging(api, db, monkeypatch):
    async def bug(_):
        raise KeyError("secret detail")

    monkeypatch.setattr(filings, "read_pages", bug)
    filing_id = (await upload(api)).json()["id"]
    await work()
    filing = await details(api, filing_id)
    assert filing["status"] == "FAILED"
    assert "went wrong" in filing["failure_reason"] and "secret" not in filing["failure_reason"]


async def test_the_same_file_is_not_read_twice(api, db):
    first = (await upload(api)).json()["id"]
    reply = await upload(api, name="copy.pdf")
    assert reply.status_code == 409
    assert reply.json()["detail"]["filing_id"] == first
    assert db.execute("SELECT count(*) FROM procrastinate_jobs").fetchone() == (1,)


async def test_a_refused_file_is_not_stored(api, db, monkeypatch):
    scanned = await upload(api, make_pdf("", ""))
    assert scanned.status_code == 422 and "scanned" in scanned.json()["detail"]
    monkeypatch.setattr(pdf, "MAX_BYTES", 1024 * 1024)
    large = await upload(api, LETTER + bytes(1024 * 1024))
    assert large.status_code == 413 and "limit is 1 MB" in large.json()["detail"]
    assert db.execute("SELECT count(*) FROM filings").fetchone() == (0,)


async def test_no_filing_is_saved_if_its_job_cannot_be_queued(api, db, monkeypatch):
    async def refuse(*_):
        raise psycopg.OperationalError

    monkeypatch.setattr("caace.jobs.queue_workflow", refuse)
    assert (await upload(api)).status_code == 503
    assert db.execute("SELECT count(*) FROM filings").fetchone() == (0,)


@pytest.mark.parametrize(
    ("name", "stored"),
    [("C:\\Users\\me\\offer.pdf", "offer.pdf"), ("../../etc/passwd", "passwd"), ("..", "..")],
)
async def test_only_the_name_of_the_file_is_kept(api, db, name, stored):
    filing_id = (await upload(api, name=name)).json()["id"]
    assert (await details(api, filing_id))["filename"] == stored


async def test_page_images(api, db):
    filing_id = (await upload(api)).json()["id"]
    reply = await api.get(f"/api/filings/{filing_id}/pages/3")
    assert reply.headers["content-type"] == "image/webp"
    assert "immutable" in reply.headers["cache-control"]
    for missing in (0, 4):
        assert (await api.get(f"/api/filings/{filing_id}/pages/{missing}")).status_code == 404


async def test_an_unknown_filing(api, db):
    unknown = "/api/filings/00000000-0000-0000-0000-000000000000"
    assert (await api.get(unknown)).status_code == 404
    assert (await api.get(f"{unknown}/pages/1")).status_code == 404
    assert (await api.post(f"{unknown}/retry")).status_code == 409


async def test_the_database_refuses_verified_without_proof(api, db):
    filing_id = (await upload(api)).json()["id"]
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            "INSERT INTO terms (filing_id, name, status, value) VALUES (%s, 'x', 'VERIFIED', '1')",
            [filing_id],
        )


def test_the_terms_match_the_inputs_of_the_calculator():
    only_shown = {"company_name", "max_shares", "offer_size", "promoters_participate"}
    inputs = set(BuybackInput.model_fields)
    for name, field in BUYBACK.fields.items():
        if field.kind == "ratio":
            who = name.removesuffix("_ratio")
            assert {f"{who}_buys", f"{who}_per"} <= inputs
        elif name not in only_shown:
            assert name in inputs
