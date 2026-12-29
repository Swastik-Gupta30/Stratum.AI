import pytest

from caace.fields import FIELDS
from caace.pdf import Page
from caace.verify import assess, disagreements, read_values, surroundings, verify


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
    return verify(FIELDS[name], value, quote, list(pages or [COVER]))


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
        ("company_name", "Letter of Offer", "Letter of Offer of Banyan", "the company making"),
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
    assert set(disagreements(GOOD | change)) == wrong


def test_values_that_are_missing_disagree_with_nothing():
    assert (
        disagreements({"offer_price": "10", "max_shares": "1", "payment_date": "2020-01-01"}) == {}
    )
    assert set(disagreements({"record_date": "2025-12-09", "payment_date": "2025-12-03"})) == {
        "record_date",
        "payment_date",
    }


def test_a_doubt_lowers_a_proven_term_and_never_raises_one():
    claims = dict.fromkeys(FIELDS, (None, None)) | {
        "offer_price": ("₹ 1,800/-", "at a price of ₹ 1,800/- per share"),
        "record_date": ("November 14, 2025", "made up"),
    }
    terms = {term.name: term for term in assess(claims, {"offer_price": "Not it."}, [COVER])}
    assert (terms["offer_price"].status, terms["offer_price"].value) == ("NEEDS_CHECK", "1800")
    assert terms["offer_price"].note == "The critic doubts this: Not it."
    doubts = {"record_date": "Not it.", "open_date": "Not it."}
    terms = {term.name: term for term in assess(claims, doubts, [COVER])}
    assert terms["offer_price"].status == "VERIFIED"
    assert terms["record_date"].note == "The AI's quote isn't in the filing."
    assert terms["open_date"].status == "NOT_FOUND"


def test_the_critic_sees_the_text_around_a_quote():
    term = check("record_date", "November 14, 2025", "Record Date | November 14, 2025")
    around = surroundings(term, [COVER], around=20)
    assert "Record Date | November 14, 2025 | Friday" in around and "Company" not in around
