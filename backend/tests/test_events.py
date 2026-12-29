"""The other four types of filing, each from the upload to the report."""

import io
from pathlib import Path

import pdfplumber
import pytest

from caace.fields import EVENTS, recognise
from caace.pdf import check_upload
from tests.pdfs import make_pdf
from tests.test_filings import details, good_answer, upload, work
from tests.test_review import approve, correct, outcome, terms_of

FILES = Path(__file__).parent / "files"
KINDS = {
    "BUYBACK": "letter",
    "OPEN_OFFER": "open-offer",
    "RIGHTS_ISSUE": "rights-issue",
    "MERGER": "merger",
    "DEMERGER": "demerger",
}


def pdf_of(event: str) -> bytes:
    return (FILES / f"{KINDS[event]}.pdf").read_bytes()


async def read(api, groq_replies, event: str) -> dict:
    """The made-up filing of this type, read and ready for review."""
    filing_id = (await upload(api, pdf_of(event))).json()["id"]
    groq_replies[:] = [good_answer] * 8
    await work()
    filing = await details(api, filing_id)
    assert (filing["status"], filing["event_type"]) == ("IN_REVIEW", event)
    return filing


def values(filing: dict, status: str = "VERIFIED") -> dict[str, str]:
    return {
        name: term["value"] for name, term in terms_of(filing).items() if term["status"] == status
    }


def results(found: dict) -> dict[str, str]:
    return {check["id"]: check["result"] for check in found["checks"]}


async def report_of(api, groq_replies, filing: dict, **investor) -> tuple[dict, str]:
    """Approve it. The report as JSON, and the text of its PDF."""
    reply = await approve(api, filing, **investor)
    assert reply.status_code == 200, reply.text
    groq_replies[:] = [good_answer]
    await work()
    found = await details(api, filing["id"])
    assert (found["status"], found["report"]["summary_note"]) == ("COMPLETED", None)
    path = f"/api/filings/{filing['id']}/report"
    report = (await api.get(f"{path}.json")).json()
    with pdfplumber.open(io.BytesIO((await api.get(f"{path}.pdf")).content)) as pdf:
        text = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    for term in report["terms"]:
        assert term["label"] in text and term["shown"] in text, term
    assert "[" not in report["summary"] and report["summary"] in text
    return report, text


# ---- Which type it is ----


@pytest.mark.parametrize("event", KINDS)
def test_every_type_is_recognised(event):
    assert recognise(check_upload(pdf_of(event))) is EVENTS[event]


@pytest.mark.parametrize(
    ("text", "event"),
    [
        ("Outcome of the board meeting", None),
        ("Open offer. Buyback offer.", None),  # as likely one as the other
        ("Open offer, open offer. After the amalgamation.", None),
        ("Open offer, open offer, open offer. After the amalgamation.", "OPEN_OFFER"),
    ],
)
def test_an_unclear_type_is_not_guessed(text, event):
    assert recognise([text]) is EVENTS.get(event)


async def test_the_uploader_can_choose_the_type(api, db):
    async def send(event: str) -> tuple[int, dict]:
        reply = await api.post(
            "/api/filings",
            files={"file": ("a.pdf", pdf_of("MERGER"), "application/pdf")},
            data={"event_type": event},
        )
        return reply.status_code, reply.json()

    status, first = await send("")
    assert status == 201
    assert (await details(api, first["id"]))["event_type"] == "MERGER"
    # The same file again as the same type is refused, however the type was found.
    assert (await send("MERGER"))[1]["detail"]["filing_id"] == first["id"]
    # As another type it is another filing, so a wrong type can be put right.
    status, second = await send("DEMERGER")
    assert status == 201 and second["id"] != first["id"]
    assert (await details(api, second["id"]))["event_type"] == "DEMERGER"
    assert (await send("DIVIDEND"))[0] == 422


async def test_a_file_of_no_known_type_asks_the_uploader(api, db):
    letter = make_pdf("A letter about the annual general meeting of the company. " * 10)
    reply = await upload(api, letter)
    assert reply.status_code == 422 and "choose it" in reply.json()["detail"]
    cursor = db.execute("SELECT count(*) FROM filings")
    assert cursor.fetchone() == (0,)


# ---- Open offer ----


async def test_an_open_offer(api, groq_replies):
    filing = await read(api, groq_replies, "OPEN_OFFER")
    assert filing["company_name"] == "Banyan Mills Limited"
    assert values(filing) == {
        "company_name": "Banyan Mills Limited",
        "acquirer": "Neem Holdings Private Limited",
        "offer_price": "150",
        "max_shares": "2600000",
        "size_percent": "26",
        "offer_size": "390000000",
        "identified_date": "2027-05-31",
        "letter_date": "2027-06-07",
        "open_date": "2027-06-14",
        "payment_date": "2027-07-12",
        "negotiated_price": "145",
        "average_price": "138.4",
    }
    # The fake AI took the first plan. The quote is widened to the revised date, which differs.
    closes = terms_of(filing)["close_date"]
    assert closes["status"] == "NEEDS_CHECK" and "several values" in closes["note"]
    assert "June 28, 2027" in closes["quote"]
    assert results(await outcome(api, filing))["OPEN-OFFER-WINDOW"] == "not_checked"

    filing = (await correct(api, filing, "close_date", "2027-06-28")).json()
    investor = {
        "shares_held": "300",
        "purchase_price": "100",
        "purchase_date": "2027-01-04",
        "market_price": "140",
        "accepted_percent": "50",
    }
    found = await outcome(api, filing, **investor)
    assert found["problems"] == []
    result = found["result"]
    assert (result["kind"], result["accepted_shares"]) == ("open_offer", 150)
    # Tender: 150 x 150 = 22,500, gain 7,500, 20% + 4% cess = 1,560.
    assert result["tender"]["after_tax"] == "20940.00"
    # Sell: 150 x 140 = 21,000, gain 6,000, tax 1,248.
    assert result["sell"]["after_tax"] == "19752.00"
    assert result["gain_after_tax"] == "1188.00"
    assert results(found) == {
        "OPEN-OFFER-SIZE": "pass",
        "OPEN-OFFER-IDENTIFIED": "pass",
        "OPEN-OFFER-WINDOW": "pass",
        "OPEN-OFFER-PAYMENT": "pass",
        "OPEN-OFFER-PRICE": "pass",
    }
    report, text = await report_of(api, groq_replies, filing, **investor)
    assert report["event_type"] == "OPEN_OFFER"
    assert "Open offer report" in text and "Tendering leaves ₹1,188.00 more after tax." in text
    assert "₹20,940.00" in text and "Tax on both: capital gains" in text


async def test_an_open_offer_needs_a_market_price(api, groq_replies):
    """The filing gives an old average at best, so a report needs a price from a person."""
    filing = await read(api, groq_replies, "OPEN_OFFER")
    filing = (await correct(api, filing, "close_date", "2027-06-28")).json()
    assert filing["example_investor"]["market_price"] == "138.4"
    filing = (await correct(api, filing, "average_price", None)).json()
    assert "market_price" not in filing["example_investor"]
    reply = await approve(api, filing)
    assert reply.status_code == 409 and "investor's values" in reply.json()["detail"]


# ---- Rights issue ----


async def test_a_rights_issue(api, groq_replies):
    filing = await read(api, groq_replies, "RIGHTS_ISSUE")
    assert values(filing) == {
        "company_name": "Banyan Foods Limited",
        "offer_price": "80",
        "max_shares": "2500000",
        "offer_size": "200000000",
        "record_date": "2027-06-04",
        "open_date": "2027-06-14",
        "renounce_date": "2027-06-23",
        "close_date": "2027-06-28",
        "allotment_date": "2027-06-29",
        "rights_ratio": "1/4",
    }
    missing = await outcome(api, filing)
    assert missing["result"] is None and missing["problems"][0]["field"] == "market_price"
    assert results(missing) == {"RIGHTS-PERIOD": "pass", "RIGHTS-TRADING": "pass"}

    investor = {"shares_held": "400", "market_price": "100"}
    result = (await outcome(api, filing, **investor))["result"]
    assert result["entitled_shares"] == 100
    # (4 x 100 + 1 x 80) / 5 = 96, so a right is worth 16.
    assert (result["price_after"], result["right_worth"]) == ("96.00", "16.00")
    assert (result["buy"]["shares"], result["buy"]["paid"], result["buy"]["change"]) == (
        500,
        "8000.00",
        "0.00",
    )
    assert (result["sell"]["received"], result["sell"]["change"]) == ("1600.00", "0.00")
    assert result["nothing"]["change"] == "-1600.00"
    report, text = await report_of(api, groq_replies, filing, **investor)
    assert "Rights issue report" in text and "Doing nothing loses ₹1,600.00 in value." in text
    assert report["outcome"]["result"]["kind"] == "rights"


async def test_a_ratio_above_one_can_be_typed(api, groq_replies):
    filing = await read(api, groq_replies, "RIGHTS_ISSUE")
    filing = (await correct(api, filing, "rights_ratio", "3 for every 2")).json()
    assert values(filing, "CORRECTED") == {"rights_ratio": "3/2"}
    found = await outcome(api, filing, shares_held="5", market_price="100")
    assert found["result"]["entitled_shares"] == 7  # 7.5
    refused = await correct(api, filing, "rights_ratio", "0 for every 2")
    assert refused.status_code == 422 and "3 for every 2" in refused.json()["detail"]


# ---- Merger and demerger ----


async def test_a_merger(api, groq_replies):
    filing = await read(api, groq_replies, "MERGER")
    assert values(filing) == {
        "company_name": "Banyan Cables Limited",
        "acquirer": "Neem Power Limited",
        "appointed_date": "2027-04-01",
        "share_ratio": "15/100",
    }
    assert set(values(filing, "NOT_FOUND")) == {"effective_date", "record_date"}

    without = await outcome(api, filing, shares_held="33")
    assert (without["problems"], without["checks"]) == ([], [])
    result = without["result"]
    assert (result["new_shares"], result["fraction"]) == (4, "0.9500")  # 4.95
    assert result["change"] is None and "Enter both" in result["note"]

    investor = {"shares_held": "100", "market_price": "60", "new_price": "420"}
    result = (await outcome(api, filing, **investor))["result"]
    # 100 x 60 = 6,000 before, and 15 x 420 = 6,300 after.
    assert (result["worth_before"], result["worth_after"]) == ("6000.00", "6300.00")
    assert (result["change"], result["change_percent"]) == ("300.00", "5.00")
    _, text = await report_of(api, groq_replies, filing, **investor)
    assert "Merger report" in text and "15 new shares, worth ₹300.00 more than before." in text
    assert "no checks for this type" in text


async def test_a_demerger(api, groq_replies):
    filing = await read(api, groq_replies, "DEMERGER")
    assert values(filing) == {
        "company_name": "Banyan Paper Limited",
        "acquirer": "Neem Packaging Limited",
        "appointed_date": "2027-04-01",
        "effective_date": "2027-06-01",
        "record_date": "2027-06-11",
        "share_ratio": "1/5",
    }
    # A price that somebody sends anyway changes nothing.
    result = (await outcome(api, filing, new_price="50", market_price="100"))["result"]
    assert result["new_shares"] == 20
    assert result["worth_after"] is None and "no market price" in result["note"]
    _, text = await report_of(api, groq_replies, filing)
    assert "Demerger report" in text and "The holding brings 20 new shares." in text


@pytest.mark.parametrize("event", ["MERGER", "DEMERGER"])
async def test_a_report_needs_the_ratio(api, groq_replies, event):
    filing = await read(api, groq_replies, event)
    filing = (await correct(api, filing, "share_ratio", None)).json()
    reply = await approve(api, filing)
    assert reply.status_code == 409 and "number of new shares" in reply.json()["detail"]


async def test_terms_of_another_type_do_not_exist(api, groq_replies):
    filing = await read(api, groq_replies, "MERGER")
    assert (await correct(api, filing, "offer_price", "5")).status_code == 404
