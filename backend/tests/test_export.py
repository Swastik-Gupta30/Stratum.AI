"""The approved report as PDF and JSON."""

import io
from decimal import Decimal

import pdfplumber
import pytest

from caace.export import _difference, _percent, _rupees, show
from tests import fake_groq
from tests.test_filings import AI_DOWN, details, good_answer, work
from tests.test_review import approve, correct, filing, ready, terms_of


@pytest.fixture
async def approved(api, as_role, filing, groq_replies) -> dict:
    """The made-up letter, approved with one more correction and a note."""
    filing = await ready(api, filing)
    filing = (await correct(api, filing, "offer_price", "700", "The price was raised")).json()
    notes = {"version": filing["version"], "notes": "Promoters stay out.\nदेखें: “x” ₹"}
    filing = (await api.put(f"/api/filings/{filing['id']}/notes", json=notes)).json()
    assert (await approve(await as_role("APPROVER"), filing)).status_code == 200
    groq_replies += [good_answer]
    await work()
    found = await details(api, filing["id"])
    assert found["status"] == "COMPLETED"
    return found


async def test_the_json_has_the_approved_values(api, approved):
    reply = await api.get(f"/api/filings/{approved['id']}/report.json")
    assert reply.headers["content-disposition"] == (
        "attachment; filename*=UTF-8''Banyan%20Looms%20Limited%20buyback%20report.json"
    )
    report = reply.json()
    terms = {term["name"]: term for term in report["terms"]}
    assert {name: term["value"] for name, term in terms.items()} == {
        name: term["value"] for name, term in terms_of(approved["report"]).items()
    }
    price = terms["offer_price"]
    assert (price["value"], price["shown"], price["status"]) == ("700", "₹700", "CORRECTED")
    assert price["correction"]["reason"] == "The price was raised"
    assert report["outcome"] == approved["report"]["outcome"]
    assert "₹700" in report["summary"] and "[" not in report["summary"]
    assert len(report["sha256"]) == 64


async def test_the_pdf_shows_the_same(api, approved):
    reply = await api.get(f"/api/filings/{approved['id']}/report.pdf")
    assert reply.headers["content-type"] == "application/pdf"
    with pdfplumber.open(io.BytesIO(reply.content)) as pdf:
        text = "\n".join(page.extract_text() for page in pdf.pages)
        links = {link["uri"] for page in pdf.pages for link in page.hyperlinks}
    flat = " ".join(text.split())
    report = (await api.get(f"/api/filings/{approved['id']}/report.json")).json()
    for term in report["terms"]:
        assert term["label"] in flat and term["shown"] in flat, term
    result = report["outcome"]["result"]
    for choice in ("tender", "sell"):
        assert _rupees(Decimal(result[choice]["after_tax"])) in flat
    assert "Tendering leaves ₹2,400.00 more after tax." in flat
    assert report["summary"] in flat and "Promoters stay out." in flat
    for check in report["outcome"]["checks"]:
        assert check["title"] in flat and check["reason"] in flat and check["url"] in links
    assert report["sha256"] in flat and "The price was raised" in flat
    again = await api.get(f"/api/filings/{approved['id']}/report.pdf")
    assert again.content == reply.content


async def test_every_word_of_the_pdf_can_be_read(api, approved):
    """Text that is there isn't always visible: a table was once dark on dark."""
    content = (await api.get(f"/api/filings/{approved['id']}/report.pdf")).content
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            picture = page.to_image(resolution=100).original.convert("L")
            scale = picture.width / page.width
            for word in page.extract_words():
                box = [word[side] * scale for side in ("x0", "top", "x1", "bottom")]
                darkest, lightest = picture.crop([round(edge) for edge in box]).getextrema()
                assert lightest - darkest > 100, word["text"]


async def test_a_report_without_a_result_says_why(api, as_role, filing, groq_replies):
    filing = (
        await correct(api, filing, "size_percent", None)
    ).json()  # the record price is missing
    assert (await approve(await as_role("APPROVER"), filing)).status_code == 200
    groq_replies += [AI_DOWN]
    await work()
    reply = await api.get(f"/api/filings/{filing['id']}/report.pdf")
    with pdfplumber.open(io.BytesIO(reply.content)) as pdf:
        flat = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    assert "There is no result, because some values are missing." in flat
    assert "Price on the record date: The filing doesn't give this." in flat
    assert "Not stated" in flat and "Put together by code, not by AI." in flat


async def test_there_is_no_file_before_the_report_is_written(api, as_role, filing):
    async def refused() -> None:
        for ending in ("pdf", "json"):
            reply = await api.get(f"/api/filings/{filing['id']}/report.{ending}")
            assert reply.status_code == 404
            assert reply.json()["detail"] == "This filing has no report yet."

    await refused()
    filing = await ready(api, filing)
    assert (await approve(await as_role("APPROVER"), filing)).status_code == 200
    await refused()  # approved, but its summary isn't written yet


async def test_the_list_counts_the_open_terms(api, filing):
    async def open_terms() -> int:
        [found] = (await api.get("/api/filings")).json()
        return found["to_check"]

    assert await open_terms() == 1
    assert (await correct(api, filing, "size_percent", "9.72")).json()["to_check"] == 0
    assert await open_terms() == 0


@pytest.mark.parametrize(
    "kind, value, shown",
    [
        ("money", "1800", "₹1,800"),
        ("money", "367.55", "₹367.55"),
        ("money", "1502.8", "₹1,502.80"),
        ("money", "9999999", "₹99,99,999"),
        ("money", "10000000", "₹1 crore"),
        ("money", "649980000", "₹64.998 crore"),
        ("money", "180000000000", "₹18,000 crore"),
        ("money", "12345678.50", "₹1,23,45,678.50"),
        ("count", "999", "999"),
        ("count", "100000000", "10,00,00,000"),
        ("percent", "24.31", "24.31%"),
        ("date", "2026-09-09", "9 Sept 2026"),
        ("ratio", "17/1706", "17 for every 1,706"),
        ("yes_no", "no", "No"),
        ("name", "A & B Limited", "A & B Limited"),
    ],
)
def test_values_look_as_on_the_site(kind, value, shown):
    assert show(kind, value) == shown


def test_amounts_and_percentages():
    amounts = [Decimal("-12.5"), Decimal("12.5"), Decimal("0.00")]
    assert [_difference(amount) for amount in amounts] == ["₹12.50 less", "₹12.50 more", "the same"]
    assert _rupees(Decimal("-1234567.5")) == "-₹12,34,567.50"
    assert [_percent(value) for value in ("20.00", "2.50", "100", "0", Decimal("1E+2"))] == [
        "20%",
        "2.5%",
        "100%",
        "0%",
        "100%",
    ]
