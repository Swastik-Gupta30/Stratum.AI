"""The terms CAACE reads from a filing. The search, the AI, the quote check, the API and the site
all use this one list, so they can't disagree about what a term is.
"""

import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal["name", "money", "count", "percent", "date", "ratio", "yes_no"]


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: Kind
    meaning: str  # tells the AI what to look for
    wording: str  # how filings usually say it: finds passages with a similar meaning
    keywords: str  # finds passages by word, in Postgres to_tsquery syntax
    # Words that must be in the quote. With several values in one quote, the first value after
    # these words is the right one. For a name, these words come straight after it.
    cue: re.Pattern[str]


@dataclass(frozen=True)
class Group:
    """Fields that belong to one agent, which asks for them in one AI call."""

    title: str
    agent: str
    fields: tuple[Field, ...]


def _cue(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.replace(" ", r"\s+"), re.IGNORECASE | re.DOTALL)


BUYBACK = (
    Group(
        "Price and size",
        "price",
        (
            Field(
                "company_name",
                "Company",
                "name",
                "Full legal name of the company buying back its shares. Quote a sentence where "
                'the name is directly followed by (the "Company").',
                "This Letter of Offer is being sent to you as a registered Equity Shareholder "
                "of the Company as on the Record Date",
                "letter & offer & sent & registered & shareholder & (consultant | clarification)",
                _cue(r"\s*[(“\"‘']+\s*(the)?\W*company"),
            ),
            Field(
                "offer_price",
                "Buyback price",
                "money",
                "Price in rupees the company pays for each equity share.",
                "Offer to buy back fully paid-up equity shares through the tender offer route "
                "at a price per equity share payable in cash",
                "price & (payable <2> cash) & tender & offer",
                _cue(r"price"),
            ),
            Field(
                "max_shares",
                "Shares to be bought",
                "count",
                "Largest number of equity shares the company will buy back. Quote from "
                "'up to' to 'equity shares'.",
                "Offer to buy back up to a number of fully paid-up equity shares of face value, "
                "representing a percentage of the equity shares",
                "offer & (buyback | (buy <-> back)) & (fully <-> paid) & (face <-> value) & "
                "representing",
                _cue(r"(up ?to|not exceeding|maximum)(?=.*shares)"),
            ),
            Field(
                "offer_size",
                "Total amount",
                "money",
                "Largest total amount in rupees the company will spend on the buyback. Quote "
                "from 'aggregate' to the amount.",
                "at a price per equity share payable in cash for an aggregate consideration of "
                "up to rupees crore",
                "(aggregate <-> (consideration | maximum)) & (payable <2> cash) & price",
                _cue(r"aggregate|consideration|maximum amount|(buy-?\s?back|offer) size"),
            ),
            Field(
                "size_percent",
                "Share of capital and reserves",
                "percent",
                "Buyback size as a percentage of paid-up capital and free reserves. If "
                "standalone and consolidated figures are given, the standalone one. It isn't the "
                "percentage of the number of shares. Quote from 'represents' to 'free reserves'.",
                "The Buyback Offer Size represents a percentage of the aggregate of the total "
                "paid-up share capital and free reserves",
                "size & represents & aggregate & (free <-> reserves) & (statutory | limit | "
                "standalone)",
                _cue(r"(represent|constitut)\w*(?=.*free reserves)"),
            ),
        ),
    ),
    Group(
        "Dates",
        "dates",
        (
            Field(
                "record_date",
                "Record date",
                "date",
                "Record date, which decides who can take part.",
                "Schedule of activities: Record Date for determining the Buyback Entitlement "
                "and the names of Eligible Shareholders",
                "record & date & determining & names & (schedule | activity)",
                _cue(r"record date"),
            ),
            Field(
                "letter_date",
                "Letter of offer sent",
                "date",
                "Last date for dispatch of the letter of offer. If the schedule doesn't give "
                "one, the date of the letter of offer itself.",
                "Schedule of activities: Last date for dispatch of Letter of Offer",
                "(dispatch <2> letter <2> offer) | (letter <2> offer <-> dated)",
                _cue(r"letter of offer"),
            ),
            Field(
                "open_date",
                "Offer opens",
                "date",
                "Date the buyback offer opens for tendering.",
                "Schedule of activities: Buyback Window Opening Date",
                "(opening <-> date) & (closing <-> date)",
                _cue(r"opening|opens"),
            ),
            Field(
                "close_date",
                "Offer closes",
                "date",
                "Date the buyback offer closes for tendering.",
                "Schedule of activities: Buyback Window Closing Date",
                "(opening <-> date) & (closing <-> date)",
                _cue(r"closing|closes"),
            ),
            Field(
                "payment_date",
                "Payment date",
                "date",
                "Last date for paying shareholders. If the schedule doesn't give one, the last "
                "date for settlement of bids.",
                "Schedule of activities: Last date of payment of consideration to Eligible "
                "Shareholders, last date of settlement of bids",
                "settlement & bids & last & date & extinguishment",
                _cue(r"payment|settlement"),
            ),
        ),
    ),
    Group(
        "Entitlement and promoters",
        "entitlement",
        (
            Field(
                "small_ratio",
                "Small shareholders",
                "ratio",
                "Shares bought for every number held, in the reserved category for small "
                "shareholders.",
                "Reserved category for Small Shareholders: Equity Shares for every Equity "
                "Shares held on the Record Date",
                "reserved & category & small & every & general",
                _cue(r"small shareholder"),
            ),
            Field(
                "general_ratio",
                "Everyone else",
                "ratio",
                "Shares bought for every number held, in the general category for all other "
                "shareholders.",
                "General category for all other Eligible Shareholders: Equity Shares for every "
                "Equity Shares held on the Record Date",
                "reserved & category & small & every & general",
                _cue(r"general category|all other|other than small"),
            ),
            Field(
                "record_price",
                "Price on the record date",
                "money",
                "Closing market price of the share on the record date, used to decide who is a "
                "small shareholder. Not the buyback price, and not the 2,00,000 limit.",
                "As on the Record Date, the closing price on the stock exchange having the "
                "highest trading volume was rupees per Equity Share. Accordingly, all Eligible "
                "Shareholders holding not more than",
                "(closing <-> price) & (highest <-> trading <-> volume) & accordingly & holding",
                _cue(r"closing price"),
            ),
            Field(
                "promoters_participate",
                "Promoters take part",
                "yes_no",
                "Whether the promoters and promoter group intend to take part in the buyback. "
                'Answer "Yes" or "No". Quote from "Promoter" to "participate" or "tender".',
                "The Promoters and Promoter Group have expressed their intention to participate "
                "or not to participate in the Buyback vide their letters dated",
                "promoter & expressed & intention & (participate | participating) & letters",
                _cue(r"promoter"),
            ),
        ),
    ),
)

FIELDS = {field.name: field for group in BUYBACK for field in group.fields}
