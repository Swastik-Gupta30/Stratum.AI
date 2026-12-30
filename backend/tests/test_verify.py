from dataclasses import replace
from datetime import date

import pytest

from caace.fields import BUYBACK, EVENTS
from caace.pdf import Page
from caace.verify import (
    Term,
    assess,
    disagreements,
    read_values,
    surroundings,
    verify,
    with_conflict,
)


def page(text: str, number: int = 1) -> Page:
    """A page where every word is 0.01 wide per letter and every line 0.1 high."""
    words, position = [], 0
    for row, line in enumerate(text.split("\n")):
        start = 0
        for word in line.split(" "):
            if word != "|":
                box = (start / 100, row / 10, (start + len(word)) / 100, row / 10 + 0.08)
                words.append((position + start, position + start + len(word), *box))
            start += len(word) + 1
        position += len(line) + 1
    return Page(number, text, words)


COVER = page(
    "Letter of Offer of Banyan Looms Limited (the “Company”)\n"
    "at a price of ₹ 1,800/- per share payable in cash\n"
    "for an aggregate consideration of up to ₹ 18,000 Crore\n"
    "Record Date | November 14, 2025 | Friday\n"
    "Opening Date | November 20, 2025 | Thursday\n"
    "Reserved category for Small Shareholders | 2 Equity Shares for every 11\n"
    "General category for all other shareholders | 17 Equity Shares for every 706\n"
    "represents 24.31% and 21.68% of paid-up capital and free reserves\n"
    "to buy back up to 10,00,00,000 (Ten Crore) Equity Shares\n"
    "Promoters expressed their intention of not participating in it"
)


def check(name: str, value: str | None, quote: str | None, *pages: Page):
    return verify(BUYBACK.fields[name], value, quote, list(pages or [COVER]))


@pytest.mark.parametrize(
    ("name", "value", "quote", "expected"),
    [
        ("company_name", "Banyan Looms Limited", "of Banyan Looms Limited (the “Company”)", None),
        ("offer_price", "₹ 1,800/-", "at a price of ₹ 1,800/- per share", "1800"),
        ("offer_price", "1,800", "AT A PRICE OF ₹1,800", "1800"),
        ("offer_size", "18,000 Crore", "consideration of up to ₹ 18,000 Crore", "180000000000"),
        ("record_date", "14 November 2025", "Record Date November 14, 2025", "2025-11-14"),
        (
            "small_ratio",
            "2 for every 11",
            "Small Shareholders | 2 Equity Shares for every 11",
            "2/11",
        ),
        (
            "size_percent",
            "24.31",
            "represents 24.31% and 21.68% of paid-up capital and free reserves",
            "24.31",
        ),
        ("max_shares", "10,00,00,000", "up to 10,00,00,000 (Ten Crore) Equity Shares", "100000000"),
        (
            "promoters_participate",
            "No",
            "Promoters expressed their intention of not participating",
            "no",
        ),
    ],
)
def test_a_real_quote_with_its_value_is_verified(name, value, quote, expected):
    term = check(name, value, quote)
    assert (term.status, term.note) == ("VERIFIED", None)
    assert term.value == (expected or value)
    assert term.page == 1 and term.quote_boxes and term.value_boxes


@pytest.mark.parametrize(
    ("name", "value", "quote", "reason"),
    [
        # Made up, or changed on the way
        ("offer_price", "₹ 1,900/-", "at a price of ₹ 1,900/- per share", "isn't in the filing"),
        ("offer_price", "₹ 1,800/-", "price of ₹ 1,800/- ... in cash", "isn't in the filing"),
        ("offer_price", "₹ 1,900/-", "at a price of ₹ 1,800/- per share", "doesn't contain"),
        ("offer_price", "₹ 18.00", "at a price of ₹ 18.00 per share", "doesn't contain"),
        ("offer_size", "18,000", "aggregate consideration of up to ₹ 18,000 Crore", "doesn't cont"),
        (
            "promoters_participate",
            "Yes",
            "Promoters expressed their intention of not participating",
            "doesn't contain",
        ),
        ("offer_price", "₹ 1,800/-", None, "gave no quote"),
        ("offer_price", "₹ 1,800/-", "...", "isn't in the filing"),
        # A real quote about something else
        ("record_date", "November 20, 2025", "Opening Date | November 20, 2025", "doesn't say"),
        ("company_name", "Letter of Offer", "Letter of Offer of Banyan", "this is the company"),
        (
            "small_ratio",
            "17 for every 706",
            "Small Shareholders | 2 Equity Shares for every 11 General category for all other shareholders | 17 Equity Shares for every 706",
            "several values",
        ),
        (
            "size_percent",
            "21.68%",
            "represents 24.31% and 21.68% of paid-up capital and free reserves",
            "several values",
        ),
    ],
)
def test_anything_less_needs_a_check(name, value, quote, reason):
    term = check(name, value, quote)
    assert term.status == "NEEDS_CHECK"
    assert reason in term.note


@pytest.mark.parametrize("nothing", [None, "", "  "])
def test_no_value_means_not_found(nothing):
    term = check("offer_price", nothing, "at a price of ₹ 1,800/-")
    assert (term.status, term.value, term.quote) == ("NOT_FOUND", None, None)


def test_a_number_cut_out_of_a_longer_one_is_not_accepted():
    longer = page("110,000 is the maximum number of shares")
    quote = "10,000 is the maximum number of shares"
    assert check("max_shares", "10,000", quote, longer).status == "NEEDS_CHECK"
    assert check("max_shares", "110,000", f"1{quote}", longer).status == "VERIFIED"


def test_the_value_is_read_from_the_filing_not_from_the_answer():
    split = page("price of ₹\n1,800.50 per share")
    term = check("offer_price", "1800.5", "price of 1,800.50 per share", split)
    assert (term.status, term.value, term.written) == ("VERIFIED", "1800.5", "₹ 1,800.50")


def test_a_later_page_can_prove_what_the_first_match_cannot():
    vague, clear = page("₹ 1,800/- per share"), page("price: ₹ 1,800/- per share", 2)
    term = check("offer_price", "₹ 1,800/-", "₹ 1,800/- per share", vague, clear)
    assert (term.status, term.page) == ("NEEDS_CHECK", 1)
    term = check("offer_price", "₹ 1,800/-", "price: ₹ 1,800/- per share", vague, clear)
    assert (term.status, term.page) == ("VERIFIED", 2)


def test_boxes_mark_the_right_words():
    term = check("record_date", "November 14, 2025", "Record Date | November 14, 2025")
    assert term.value_boxes == [(0.14, 0.3, 0.31, 0.38)]
    assert term.quote_boxes == [(0.0, 0.3, 0.11, 0.38), (0.14, 0.3, 0.31, 0.38)]


def test_boxes_follow_a_quote_over_two_lines():
    term = check("offer_price", "₹ 1,800/-", "price of ₹ 1,800/- per share payable in cash for an")
    assert [round(box[1], 2) for box in term.quote_boxes] == [0.1, 0.2]


@pytest.mark.parametrize(
    ("kind", "text", "values"),
    [
        (
            "money",
            "₹ 367.55 /- and Rs. 64,99,80,000 and INR 5 crore",
            ["367.55", "649980000", "50000000"],
        ),
        ("money", "2.41% of 10,00,00,000 shares on March 31, 2025", []),
        ("money", "₹\n1.50 lakh", ["150000"]),
        ("count", "up to 14,13,000 shares of ₹ 10/- each, 2.62%", ["1413000"]),
        ("count", "₹ 5 and 18,000 crore", []),
        ("percent", "9.44% or 10 per cent", ["9.44", "10"]),
        ("ratio", "6 (Six) Equity Share for every 31(Thirty One)", ["6/31"]),
        ("ratio", "1 fully paid-up equity share out of every 27 held", ["1/27"]),
        (
            "ratio",
            "1.8 (One point eight) equity shares of ₹ 2 each of A for every 10 (Ten) equity shares",
            ["1.8/10"],
        ),
        ("ratio", "3 Rights Equity Shares for every 2 (Two) Equity Shares held", ["3/2"]),
        ("ratio", "1 (One) Equity Share of INR 5 each to those of B holding 3 (Three)", ["1/3"]),
        ("ratio", "300 shares were sold. 5 equity shares for every 7 held", ["5/7"]),
        ("ratio", "2 equity shares for every 26% held", []),
        ("money", "₹2,458.42* Lakhs", ["245842000"]),
        ("date", "Monday ,February 09,\n2026", ["2026-02-09"]),
        ("date", "14th November, 2025; 05/06/2025; 31 Feb 2025", ["2025-11-14", "2025-06-05"]),
        ("yes_no", "expressed their intention to participate", ["yes"]),
        ("yes_no", "expressed their intention to not participate", ["no"]),
        ("yes_no", "their intention vide letters dated May 1, 2025, of participating", ["yes"]),
        ("yes_no", "their intention vide letters dated May 1, 2025 to not participate", ["no"]),
        ("yes_no", "Promoters intend to and may participate", ["yes"]),
        ("yes_no", "do not intend to participate", []),
        ("yes_no", "have an option to participate", []),
        ("yes_no", "INTENTION OF THE PROMOTERS TO PARTICIPATE", []),
    ],
)
def test_reading_values(kind, text, values):
    assert [found.value for found in read_values(kind, text)] == values


def test_a_number_alone_in_a_table_cell_can_be_an_amount():
    row = "(a) | Highest negotiated price per share | 209.00\n(b) | Average of 60 days | 7 days"
    assert [found.value for found in read_values("money", row, in_cell=True)] == ["209"]
    assert list(read_values("money", row)) == []


# ---- The other types of filing ----


@pytest.mark.parametrize(
    ("event", "name", "value", "quote", "expected"),
    [
        ("OPEN_OFFER", "company_name", "A Limited", "of A Limited (“Target Company”)", "A Limited"),
        ("OPEN_OFFER", "company_name", "A Limited", "Target Company | A Limited", "A Limited"),
        (
            "OPEN_OFFER",
            "company_name",
            "A Limited",
            "The Target Company, i.e., A Limited, is",
            "A Limited",
        ),
        (
            "OPEN_OFFER",
            "acquirer",
            "B Limited",
            "Acquirer | B Limited, a private company",
            "B Limited",
        ),
        ("OPEN_OFFER", "acquirer", "Mr. B", "by Mr. B (hereinafter the “Acquirer 1”)", "Mr. B"),
        ("OPEN_OFFER", "negotiated_price", "209.00", "negotiated price | 209.00", "209"),
        # A row with the planned and the revised date: only the revised one counts.
        (
            "OPEN_OFFER",
            "open_date",
            "Friday, December 11, 2026",
            "Commencement of tendering | Thursday, December 10, 2026 | Friday, December 11, 2026",
            "2026-12-11",
        ),
        (
            "RIGHTS_ISSUE",
            "company_name",
            "C Limited",
            "ELIGIBLE EQUITY SHAREHOLDERS OF C Limited",
            "C Limited",
        ),
        (
            "RIGHTS_ISSUE",
            "rights_ratio",
            "3 Rights Equity Shares for every 2",
            "in the ratio of 3 Rights Equity Shares for every 2",
            "3/2",
        ),
        ("MERGER", "company_name", "D Limited", "of D Limited (“Transferor Company”)", "D Limited"),
        ("MERGER", "acquirer", "E Limited", "into E Limited (“Amalgamated Company”)", "E Limited"),
        ("DEMERGER", "acquirer", "F Limited", "equity shares of F Limited", "F Limited"),
        # A short name before the role, and all of it in one pair of brackets
        (
            "DEMERGER",
            "company_name",
            "G Limited",
            "of G Limited (“G”) (“Demerged Company”)",
            "G Limited",
        ),
        (
            "MERGER",
            "company_name",
            "H (India) Limited (‘H’/ ‘Transferor Company’)",
            "of H (India) Limited (‘H’/ ‘Transferor Company’)",
            "H (India) Limited",
        ),
        # A former name isn't part of the name.
        (
            "RIGHTS_ISSUE",
            "company_name",
            "J LIMITED (Formerly known as K Limited)",
            "“Our Company” | J LIMITED (Formerly known as K Limited)",
            "J LIMITED",
        ),
        (
            "RIGHTS_ISSUE",
            "company_name",
            "L Limited",
            "“L Limited”, “L”, “LL”, “The Company”, “Our Company” or “Issuer” | L Limited",
            "L Limited",
        ),
        (
            "BUYBACK",
            "max_shares",
            "65,934,065",
            "Offer for buy back of upto 65,934,065 fully paid-up Equity Shares",
            "65934065",
        ),
    ],
)
def test_each_type_has_its_own_proof(event, name, value, quote, expected):
    term = verify(EVENTS[event].fields[name], value, quote, [page(quote)])
    assert (term.status, term.value) == ("VERIFIED", expected)


@pytest.mark.parametrize(
    ("event", "name", "value", "quote"),
    [
        # The one company for the other
        ("OPEN_OFFER", "company_name", "B Limited", "by B Limited (“Acquirer”)"),
        ("OPEN_OFFER", "acquirer", "A Limited", "of A Limited (“Target Company”)"),
        ("MERGER", "company_name", "E Limited", "with E Limited (“Transferee Company”)"),
        ("MERGER", "acquirer", "D Limited", "of D Limited (“Transferor Company”)"),
        ("DEMERGER", "company_name", "F Limited", "into F Limited (“Resulting Company”)"),
        ("DEMERGER", "company_name", "F Limited", "F Limited (“F”) (“Resulting Company”)"),
        # The date that was planned at first, and a quote that leaves the revised one out
        ("OPEN_OFFER", "close_date", "June 10, 2027", "Closure | June 10, 2027 | June 28, 2027"),
        # Two rows of a table in one, with the dates of both
        (
            "OPEN_OFFER",
            "close_date",
            "June 28, 2027",
            "Offer Closing Date Last date of communicating rejection | June 1, 2027 June 9, 2027"
            " | June 14, 2027 June 28, 2027",
        ),
        (
            "OPEN_OFFER",
            "open_date",
            "June 28, 2027",
            "Identified Date Offer Opening Date | June 1, 2027 June 9, 2027 | June 14, 2027 June 28, 2027",
        ),
        # The end of one row, and the next row with its date
        (
            "OPEN_OFFER",
            "payment_date",
            "June 28, 2027",
            "and payment of consideration Last date for publication | June 14, 2027 | June 28, 2027",
        ),
        (
            "OPEN_OFFER",
            "payment_date",
            "June 28, 2027",
            "and payment of consideration Last date for publication | June 28, 2027",
        ),
        # Headings with their dates in the next line
        (
            "RIGHTS_ISSUE",
            "close_date",
            "June 1, 2027",
            "ISSUE OPENS ON ISSUE CLOSES ON\nTUESDAY, JUNE 1, 2027 MONDAY, JUNE 28, 2027",
        ),
        # When the basis is finalised, not when the shares are allotted
        ("RIGHTS_ISSUE", "allotment_date", "June 28, 2027", "Basis of Allotment | June 28, 2027"),
    ],
)
def test_the_wrong_one_of_two_needs_a_check(event, name, value, quote):
    shown = quote.removesuffix(" | June 28, 2027") if name == "close_date" else quote
    term = verify(EVENTS[event].fields[name], value, shown, [page(quote)])
    assert term.status == "NEEDS_CHECK"


# ---- Does the filing contradict itself? ----


@pytest.mark.parametrize(
    ("event", "name", "value", "elsewhere"),
    [
        (
            "BUYBACK",
            "payment_date",
            "2026-12-14",
            "Settlement date | The date (i.e. Friday, December 11, 2026) on which",
        ),
        (
            "BUYBACK",
            "payment_date",
            "2026-12-11",
            "Last date of settlement of bids by the exchange | December 14, 2026 | Monday",
        ),
        ("BUYBACK", "offer_price", "640", "at the Buyback Price of ₹ 650 per share"),
        ("OPEN_OFFER", "negotiated_price", "14.5", "Negotiated price | Rs. 15.30/- per share"),
        (
            "OPEN_OFFER",
            "identified_date",
            "2026-12-08",
            "The Identified Date for this Open Offer as per the schedule of key activities is November 09, 2026",
        ),
        (
            "RIGHTS_ISSUE",
            "max_shares",
            "154441240",
            "The issue of up to 15,44,41,420 Rights Equity Shares",
        ),
        (
            "DEMERGER",
            "appointed_date",
            "2026-08-31",
            "September 01, 2026, shall be the Second Appointed Date",
        ),
        ("MERGER", "effective_date", "2026-08-31", "from November 01, 2026 (Effective Date)"),
    ],
)
def test_another_value_elsewhere_is_a_contradiction(event, name, value, elsewhere):
    asked = EVENTS[event].fields[name]
    here = Term(name, "VERIFIED", value=value, proven=True)
    found = with_conflict(asked, here, [page("Nothing here"), page(elsewhere, 7)]).conflict
    assert found and found["page"] == 7 and found["quote"] in elsewhere and found["quote_boxes"]
    # Without a proven value there is nothing to contradict.
    assert not with_conflict(asked, replace(here, proven=False), [page(elsewhere)]).conflict


@pytest.mark.parametrize(
    ("event", "name", "value", "elsewhere"),
    [
        ("BUYBACK", "record_date", "2026-11-20", "Record Date | November 20, 2026"),
        # Another date that is only counted from this one
        (
            "BUYBACK",
            "record_date",
            "2026-11-20",
            "five days from the Record Date, i.e., November 27, 2026",
        ),
        # An older event
        (
            "BUYBACK",
            "record_date",
            "2026-11-20",
            "shares held on the record date, i.e., April 7, 2021",
        ),
        (
            "BUYBACK",
            "offer_price",
            "1800",
            "multiplied by the Buyback Price, i.e., up to ₹ 18,000 Crore",
        ),
        ("BUYBACK", "offer_size", "1500000000", "25% of the Buyback Size of up to ₹ 100 crores"),
        (
            "BUYBACK",
            "max_shares",
            "19200000",
            "intend to participate in the Buy-back up to 6,54,88,962 shares",
        ),
        (
            "OPEN_OFFER",
            "offer_price",
            "15.3",
            "an offer price of Rs. 10.30/- (Rupees Ten) per partly paid-up share",
        ),
        # The planned and the revised date
        (
            "OPEN_OFFER",
            "identified_date",
            "2026-12-08",
            "Identified Date | November 09, 2026 | December 08, 2026",
        ),
        # Of another row of the table
        (
            "OPEN_OFFER",
            "identified_date",
            "2026-12-08",
            "Last date for dispatch to the shareholders as on the Identified Date | December 16, 2026",
        ),
        # From one date to another
        (
            "RIGHTS_ISSUE",
            "record_date",
            "2026-12-01",
            "Record Date | December 17, 2026 to January 11, 2027",
        ),
        # Counted from the day on which it should have been
        (
            "OPEN_OFFER",
            "payment_date",
            "2026-12-24",
            "for 20 days from December 4, 2026 (being the last date for payment of consideration)",
        ),
        # Three headings, and the three dates below them without their columns
        (
            "RIGHTS_ISSUE",
            "close_date",
            "2027-01-11",
            "ISSUE OPENS ON | ISSUE CLOSES ON\nTHURSDAY, 17 DECEMBER, 2026 MONDAY, 11 JANUARY, 2027",
        ),
    ],
)
def test_what_is_no_contradiction(event, name, value, elsewhere):
    here = Term(name, "VERIFIED", value=value, proven=True)
    assert not with_conflict(EVENTS[event].fields[name], here, [page(elsewhere)]).conflict


def test_the_price_of_an_earlier_buyback_is_no_contradiction():
    asked = BUYBACK.fields["offer_price"]
    here = Term("offer_price", "VERIFIED", value="640", proven=True)
    earlier = page("Approved on May 5, 2024 at the Buyback Price of ₹ 500. It ended in June.")
    dates = [date(2026, 11, 20)]
    assert not with_conflict(asked, here, [earlier], dates).conflict
    # Without dates to compare with, or with one that is near, a person has to look.
    assert with_conflict(asked, here, [earlier]).conflict
    assert with_conflict(asked, here, [earlier], [date(2024, 6, 3)]).conflict
    undated = page("It ended on May 5, 2024. The Buyback Price is ₹ 500 per share")
    assert with_conflict(asked, here, [undated], dates).conflict


def test_the_bids_can_be_settled_just_before_the_shareholders_are_paid():
    asked = BUYBACK.fields["payment_date"]
    row = "Last date for payment of consideration to Shareholders | December 15, 2026"
    settled = page("Last date of settlement of bids on the exchange | December 14, 2026")
    others = [
        page("Last date of settlement of bids on the exchange | December 11, 2026"),
        page("Last date of settlement of bids on the exchange | December 16, 2026"),
        page("Last date of payment to Shareholders | December 14, 2026"),
    ]
    here = verify(asked, "December 15, 2026", row, [page(row)])
    assert here.proven and not with_conflict(asked, here, [settled]).conflict
    assert all(with_conflict(asked, here, [other]).conflict for other in others)


def test_a_contradiction_needs_a_check():
    claims = dict.fromkeys(BUYBACK.fields, (None, None)) | {
        "record_date": ("November 14, 2025", "Record Date | November 14, 2025")
    }
    pages = [COVER, page("The Record Date is November 17, 2025", 9)]
    terms = {term.name: term for term in assess(BUYBACK, claims, {}, pages)}
    term = terms["record_date"]
    assert (term.status, term.value) == ("NEEDS_CHECK", "2025-11-14")
    assert term.note == (
        "The filing gives another value on page 9: “Record Date is November 17, 2025”."
    )
    doubted = assess(BUYBACK, claims, {"record_date": "Not it."}, pages)
    assert {term.name: term.note for term in doubted}["record_date"] == (
        "The critic doubts this: Not it."
    )


# ---- Do the values fit together? ----

GOOD = {
    "offer_price": "1800",
    "max_shares": "100000000",
    "offer_size": "180000000000",
    "record_date": "2025-11-14",
    "open_date": "2025-11-20",
    "close_date": "2025-11-26",
    "payment_date": "2025-12-03",
}


@pytest.mark.parametrize(
    ("change", "wrong"),
    [
        ({}, set()),
        ({"offer_size": "179000000000"}, set()),  # rounded, by less than 1%
        ({"offer_size": "18000000000"}, {"offer_price", "max_shares", "offer_size"}),
        ({"offer_price": "10"}, {"offer_price", "max_shares", "offer_size"}),
        ({"close_date": "2025-11-19"}, {"open_date", "close_date"}),
        ({"open_date": "2025-11-14"}, set()),  # the same day breaks a rule, but can be right
        ({"record_date": "2025-12-01"}, {"record_date", "open_date"}),
    ],
)
def test_values_that_cannot_all_be_right(change, wrong):
    assert set(disagreements(BUYBACK, GOOD | change)) == wrong


def test_values_that_are_missing_disagree_with_nothing():
    assert (
        disagreements(
            BUYBACK, {"offer_price": "10", "max_shares": "1", "payment_date": "2020-01-01"}
        )
        == {}
    )
    assert set(
        disagreements(BUYBACK, {"record_date": "2025-12-09", "payment_date": "2025-12-03"})
    ) == {
        "record_date",
        "payment_date",
    }


def test_a_doubt_lowers_a_proven_term_and_never_raises_one():
    claims = dict.fromkeys(BUYBACK.fields, (None, None)) | {
        "offer_price": ("₹ 1,800/-", "at a price of ₹ 1,800/- per share"),
        "record_date": ("November 14, 2025", "made up"),
    }
    terms = {
        term.name: term for term in assess(BUYBACK, claims, {"offer_price": "Not it."}, [COVER])
    }
    assert (terms["offer_price"].status, terms["offer_price"].value) == ("NEEDS_CHECK", "1800")
    assert terms["offer_price"].note == "The critic doubts this: Not it."
    doubts = {"record_date": "Not it.", "open_date": "Not it."}
    terms = {term.name: term for term in assess(BUYBACK, claims, doubts, [COVER])}
    assert terms["offer_price"].status == "VERIFIED"
    assert terms["record_date"].note == "The AI's quote isn't in the filing."
    assert terms["open_date"].status == "NOT_FOUND"


def test_the_critic_sees_the_text_around_a_quote():
    term = check("record_date", "November 14, 2025", "Record Date | November 14, 2025")
    around = surroundings(term, [COVER], around=20)
    assert "Record Date | November 14, 2025 | Friday" in around and "Company" not in around
