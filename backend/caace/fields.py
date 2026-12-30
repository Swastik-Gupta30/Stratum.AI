"""The types of filing CAACE reads, and the terms of each. The search, the AI, the quote check, the
API and the site all use this one list, so they can't disagree about what a term is.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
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
    # A name can also come straight after some words, such as "shareholders of".
    before: re.Pattern[str] | None = None
    # A schedule may have a column of planned dates and one of revised dates. The last one counts.
    revised: bool = False
    # The amount often stands in a table cell without a rupee sign.
    in_cell: bool = False
    # A ratio of any size, such as 3 for every 2. In a buyback it can't be more than one.
    swap: bool = False
    # What a filing calls this value wherever it states it. The same words with another value right
    # after them, on any page, are a contradiction.
    stated: re.Pattern[str] | None = None
    # If a date's quote has these words, a place without them may give a date just before it.
    exact: re.Pattern[str] | None = None


@dataclass(frozen=True)
class Group:
    """Fields that belong to one agent, which asks for them in one AI call."""

    title: str
    agent: str
    fields: tuple[Field, ...]


def _cue(pattern: str) -> re.Pattern[str]:
    """Any white space fits a space, and "up ?to" also fits "upto"."""
    spaces = pattern.replace(" ?", r"\s*").replace(" ", r"\s+")
    return re.compile(spaces, re.IGNORECASE | re.DOTALL)


# A company may have a short name before its role: A Limited (“A”) (“Demerged Company”).
_SHORT_NAME = r"(\s*\([^|()]{0,60}\)){0,2}"


@dataclass(frozen=True)
class Event:
    """A type of corporate action, and what CAACE reads from its filing."""

    id: str  # `filings.event_type`
    name: str
    document: str  # for the agents: what they are reading
    groups: tuple[Group, ...]
    order: tuple[str, ...]  # dates that can only be in this order
    needed: tuple[str, ...]  # without these there is nothing to report
    needed_text: str
    signs: re.Pattern[str]  # on the first pages of every such filing, and of no other
    # The report's summary if the AI's can't be used. A sentence needs all of its terms.
    summary: tuple[str, ...]

    @cached_property
    def fields(self) -> dict[str, Field]:
        return {field.name: field for group in self.groups for field in group.fields}

    def about(self, prompt: str) -> str:
        """The prompt, saying what the agent is reading."""
        return prompt.replace("DOCUMENT", self.document)


_BUYBACK = (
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
                stated=_cue(r"\b(buy-?\s?back|offer) price"),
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
                stated=_cue(r"\bbuy-?\s?back (of )?up ?to"),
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
                stated=_cue(
                    r"\baggregate (maximum )?(amount|consideration)|\bbuy-?\s?back (offer )?size"
                ),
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
                stated=_cue(r"\brecord date"),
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
                stated=_cue(
                    r"\bbuy-?\s?back (offer )?(window )?(opening date|opens on)"
                    r"|\bdate of opening of (the )?(buy-?\s?back|offer)"
                ),
            ),
            Field(
                "close_date",
                "Offer closes",
                "date",
                "Date the buyback offer closes for tendering.",
                "Schedule of activities: Buyback Window Closing Date",
                "(opening <-> date) & (closing <-> date)",
                _cue(r"closing|closes"),
                stated=_cue(
                    r"\bbuy-?\s?back (offer )?(window )?(closing date|closes on)"
                    r"|\bdate of closing of (the )?(buy-?\s?back|offer)"
                ),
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
                stated=_cue(
                    r"\bsettlement date|\blast date (of|for) [^|.]{0,60}(settlement|payment)"
                ),
                # The exchange may settle the bids just before the shareholders are paid.
                exact=_cue(r"\blast date (of|for) [^|.]{0,60}payment"),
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

_TARGET = r"""["“'‘]\s*(the\s+)?target"""

_OPEN_OFFER = (
    Group(
        "Price and size",
        "price",
        (
            Field(
                "company_name",
                "Target company",
                "name",
                "Full legal name of the company whose shares the acquirer offers to buy. Quote a "
                'place where the name is followed by (“Target Company”), or a table row "Target '
                'Company | name".',
                "Definitions and abbreviations: Target Company | name of the company, Limited",
                "target & company & (definition | abbreviation | term)",
                _cue(
                    rf"(?:(?!limited|acquirer).){{0,300}}?{_TARGET}"
                    r"|\W{0,4}a listed (public )?company"
                ),
                before=_cue(
                    r"target company([^|]{0,40}\||, (i\.e\.|namely),?)\s*$"
                    r"|public shareholders of( the)?\s*$"
                ),
            ),
            Field(
                "offer_price",
                "Offer price",
                "money",
                "Price in rupees the acquirer pays for each equity share.",
                "Open offer at an offer price per equity share payable in cash",
                "offer & price & per & share & (payable <2> cash)",
                _cue(r"price"),
                stated=_cue(r"\boffer price"),
            ),
            Field(
                "max_shares",
                "Shares wanted",
                "count",
                "Largest number of equity shares the acquirer will buy in the open offer. Quote "
                "from 'up to' to 'equity shares'.",
                "Open offer to acquire up to a number of fully paid-up equity shares, representing "
                "a percentage of the voting share capital",
                "acquire & (up <-> to | upto) & shares & representing & capital",
                _cue(r"(up ?to|not exceeding|maximum|acquisition of)(?=.*shares)"),
                stated=_cue(r"\bacqui(re|sition of) up ?to"),
            ),
            Field(
                "size_percent",
                "Share of all shares",
                "percent",
                "Shares wanted in the open offer as a percentage of the target company's total "
                "voting capital. Not the percentage that somebody holds already. Quote from "
                "'representing' to 'capital'.",
                "Open offer to acquire equity shares representing a percentage of the voting "
                "share capital of the target company",
                "acquire & (up <-> to | upto) & shares & representing & capital",
                _cue(r"(represent|constitut)\w*(?=.*capital)"),
            ),
            Field(
                "offer_size",
                "Total amount",
                "money",
                "Total amount in rupees the acquirer pays if every share it wants is tendered: "
                "the maximum consideration. Not the amount in escrow, and not what the sellers "
                "get.",
                "Assuming full acceptance, the total consideration payable by the acquirer under "
                "the open offer, maximum consideration",
                "(maximum | total) & consideration & assuming & full & acceptance",
                _cue(r"aggregat\w*|consideration|maximum|fund\w*"),
                stated=_cue(r"\bmaximum consideration"),
            ),
        ),
    ),
    Group(
        "Dates",
        "dates",
        (
            Field(
                "identified_date",
                "Identified date",
                "date",
                "Identified Date, which decides who is sent the letter of offer. If the schedule "
                "has a planned and a revised date, the revised one. Quote the whole row.",
                "Schedule of activities: Identified Date for determining the shareholders to whom "
                "the letter of offer shall be sent",
                "identified & date & (schedule | activity | tentative)",
                _cue(r"identified date"),
                revised=True,
                stated=_cue(r"\bidentified date"),
            ),
            Field(
                "letter_date",
                "Letter of offer sent",
                "date",
                "Date by which the letter of offer is dispatched to the shareholders. If the "
                "schedule has a planned and a revised date, the revised one. Quote the whole row.",
                "Schedule of activities: Date by which the letter of offer is to be dispatched to "
                "the shareholders",
                "(dispatched | despatched | dispatch) & letter & offer & (schedule | activity | "
                "identified)",
                _cue(r"letter of offer|\blo[of]{1,2}\b"),
                revised=True,
            ),
            Field(
                "open_date",
                "Offer opens",
                "date",
                "Date the tendering period begins. If the schedule has a planned and a revised "
                "date, the revised one. Quote the whole row.",
                "Schedule of activities: Date of commencement of the tendering period, offer "
                "opening date",
                "(commencement | opening) & tendering & period & (closing | closure | expiry)",
                _cue(r"commencement|opening|opens"),
                revised=True,
                stated=_cue(
                    r"\b(commencement|opening) of (the )?tendering period"
                    r"|\boffer (opening date|opens on)"
                ),
            ),
            Field(
                "close_date",
                "Offer closes",
                "date",
                "Date the tendering period ends. If the schedule has a planned and a revised "
                "date, the revised one. Quote the whole row.",
                "Schedule of activities: Date of closure of the tendering period, offer closing "
                "date",
                "(commencement | opening) & tendering & period & (closing | closure | expiry)",
                _cue(r"closing|closure|closes|expiry"),
                revised=True,
                stated=_cue(
                    r"\b(closure|closing|expiry) of (the )?tendering period"
                    r"|\boffer (closing date|closes on)"
                ),
            ),
            Field(
                "payment_date",
                "Payment date",
                "date",
                "Last date for paying the shareholders whose shares are accepted. If the schedule "
                "has a planned and a revised date, the revised one. Quote the whole row.",
                "Schedule of activities: Last date of communicating rejection or acceptance and "
                "completion of payment of consideration",
                "payment & consideration & (acceptance | rejection | completion) & date & last",
                _cue(r"payment"),
                revised=True,
                stated=_cue(r"\blast date (of|for) [^|.]{0,60}payment of consideration"),
            ),
        ),
    ),
    Group(
        "Acquirer and price floor",
        "entitlement",
        (
            Field(
                "acquirer",
                "Acquirer",
                "name",
                "Full name of the person or company that makes the open offer. If there are "
                "several, the first one. Quote a place where the name is followed by "
                '(“Acquirer”) or (“Acquirer 1”), or a table row "Acquirer | name".',
                "Definitions and abbreviations: Acquirer | name of the acquirer",
                "acquirer & (definition | abbreviation | term)",
                _cue(
                    r"""(?:(?!target).){0,400}?["“'‘]\s*(the\s+)?acquirer\s*-?\s*[1i]?\s*["”'’]"""
                ),
                before=_cue(r"\|?\s*acquirer\s*-?\s*1?[^|]{0,20}\|\s*$"),
            ),
            Field(
                "negotiated_price",
                "Price agreed with the sellers",
                "money",
                "Highest negotiated price per share under the agreement that led to the open "
                "offer. It is in the table that justifies the offer price. Null if it says not "
                "applicable.",
                "Justification of offer price: the highest negotiated price per share of the "
                "target company for any acquisition under the agreement attracting the obligation "
                "to make a public announcement",
                "highest & negotiated & price & agreement & obligation",
                _cue(r"negotiated price"),
                in_cell=True,
                stated=_cue(r"\bnegotiated price"),
            ),
            Field(
                "average_price",
                "60-day average market price",
                "money",
                "Volume-weighted average market price of the share over the sixty trading days "
                "before the public announcement. It is in the table that justifies the offer "
                "price. Null if it says not applicable, as for shares that aren't traded often.",
                "Justification of offer price: the volume-weighted average market price for a "
                "period of sixty trading days immediately preceding the date of the public "
                "announcement",
                "volume & weighted & average & market & price & sixty & trading & days",
                _cue(r"average\s+(market\s+)?price"),
                in_cell=True,
            ),
        ),
    ),
)

_RIGHTS_ISSUE = (
    Group(
        "Price and size",
        "price",
        (
            Field(
                "company_name",
                "Company",
                "name",
                "Full legal name of the company that issues the shares. Quote a place where the "
                "name is followed by (“Company” or “Issuer”), or by its definition as our "
                "Company.",
                "Our Company, formerly known as, (“the Company” or “the Issuer”) was incorporated "
                "as a public limited company",
                "company & issuer & (definition | abbreviation | term | formerly)",
                _cue(
                    r"""[^|"“'‘]{0,80}?["“'‘]\s*(the\s+|our\s+)?(company|issuer)"""
                    r"""|\W{0,4}(a|is a)\s+(public|company)"""
                    # A definition with every name in quotes: “A Limited”, “A”, “the Company”
                    r"""|(\W{0,4}["“‘'][^|"”’'“‘]{1,40}["”’']){0,5}"""
                    r"""\W{0,4}["“‘'](the |our )?company"""
                ),
                before=_cue(
                    r"(shareholders of|our company|the issuer|the company)"
                    r"[^|.]{0,60}?[|,:(“\"]?\s*$"
                ),
            ),
            Field(
                "offer_price",
                "Issue price",
                "money",
                "Price in rupees of each rights equity share, with the premium. Not the face "
                "value and not the premium alone.",
                "Issue of fully paid-up equity shares for cash at a price per rights equity share "
                "including a premium",
                "issue & price & per & rights & equity & share & premium",
                _cue(r"price"),
                stated=_cue(r"\bissue price"),
            ),
            Field(
                "max_shares",
                "New shares",
                "count",
                "Largest number of rights equity shares the company issues. Quote from 'up to' "
                "to 'equity shares'.",
                "Issue of up to a number of fully paid-up equity shares of face value on a rights "
                "basis to the eligible equity shareholders",
                "issue & (up <-> to | upto) & equity & shares & rights & basis",
                _cue(r"(up ?to|not exceeding|maximum|issue of)(?=.*shares)"),
                stated=_cue(r"\bissue of up ?to"),
            ),
            Field(
                "offer_size",
                "Total amount",
                "money",
                "Largest total amount in rupees the company raises with the issue. Quote from "
                "'aggregating' to the amount and its unit.",
                "Rights equity shares for cash at a price aggregating up to rupees lakhs or "
                "crores on a rights basis",
                "issue & aggregating & (up <-> to | upto) & rights & basis",
                _cue(r"aggregat\w*|issue size|consideration"),
                stated=_cue(r"\bequity shares (for an amount )?aggregating( up ?to)?|\bissue size"),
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
                "Record date, which decides which shareholders can apply.",
                "Eligible equity shareholders on the record date",
                "record & date & eligible & shareholders & ratio",
                _cue(r"record date"),
                stated=_cue(r"\brecord date"),
            ),
            Field(
                "open_date",
                "Issue opens",
                "date",
                "Date the rights issue opens for applications.",
                "Issue schedule: Issue Opening Date",
                "issue & opening & date & closing",
                _cue(r"opening|opens"),
                stated=_cue(r"\bissue (opening date|opens on)"),
            ),
            Field(
                "renounce_date",
                "Last day to sell the rights",
                "date",
                "Last date for on-market renunciation of the rights entitlements, which means "
                "selling them on the stock exchange. Not the date for off-market transfers.",
                "Issue schedule: Last date for on market renunciation of rights entitlements",
                "market & renunciation & date & last",
                _cue(r"renunciation"),
                stated=_cue(r"\b(last date|closing date) (of|for) on.market renunciation"),
            ),
            Field(
                "close_date",
                "Issue closes",
                "date",
                "Date the rights issue closes for applications.",
                "Issue schedule: Issue Closing Date",
                "issue & opening & date & closing",
                _cue(r"closing|closes"),
                stated=_cue(r"\bissue (closing date|closes on)"),
            ),
            Field(
                "allotment_date",
                "Shares allotted",
                "date",
                "Date, or expected date, of allotment of the new shares. Not the date on which "
                "the basis of allotment is finalised.",
                "Issue schedule: Date of allotment",
                "date & allotment & credit & listing & (schedule | programme | closing)",
                _cue(r"(?<!basis\sof\s)allotment"),
                stated=_cue(r"\bdate of allotment"),
            ),
        ),
    ),
    Group(
        "Entitlement",
        "entitlement",
        (
            Field(
                "rights_ratio",
                "Rights entitlement",
                "ratio",
                "New shares a shareholder can buy for every number held on the record date. Quote "
                "from 'ratio of' to 'held'.",
                "Rights basis in the ratio of rights equity shares for every equity shares held "
                "by the eligible equity shareholders on the record date",
                "ratio & rights & every & held & record & date",
                _cue(r"ratio|entitle\w*"),
                swap=True,
            ),
        ),
    ),
)


def _scheme_dates() -> Group:
    return Group(
        "Dates",
        "dates",
        (
            Field(
                "appointed_date",
                "Appointed date",
                "date",
                "Appointed Date of the scheme, from which it counts in the accounts.",
                "The Appointed Date of the scheme means",
                "appointed & date & scheme",
                _cue(r"appointed date"),
                stated=_cue(r"\bappointed date"),
            ),
            Field(
                "effective_date",
                "Effective date",
                "date",
                "Date on which the scheme became or becomes effective. Null if the filing only "
                "says that it depends on approvals.",
                "The scheme has become effective from, Effective Date",
                "effective & date & scheme",
                _cue(r"effective"),
                stated=_cue(r"\beffective date"),
            ),
            Field(
                "record_date",
                "Record date",
                "date",
                "Record date, which decides which shareholders get the new shares.",
                "Record Date fixed for determining the shareholders who are entitled to the new "
                "equity shares under the scheme",
                "record & date & shareholders",
                _cue(r"record date"),
                stated=_cue(r"\brecord date"),
            ),
        ),
    )


_MERGER = (
    Group(
        "Companies",
        "price",
        (
            Field(
                "company_name",
                "Company that is absorbed",
                "name",
                "Full legal name of the company that stops existing: the transferor or "
                "amalgamating company. If there are several, the one whose shareholders get new "
                "shares. Quote a place where the name is followed by its role in brackets.",
                "Scheme of amalgamation of the Transferor Company or Amalgamating Company with "
                "the Transferee Company",
                "(transferor | amalgamating) & company & (amalgamation | merger | absorption)",
                _cue(
                    _SHORT_NAME + r"""\W{0,3}[(“"‘'][^|)]{0,60}?"""
                    r"(transferor|amalgamating|merging|merged) compan"
                ),
            ),
            Field(
                "acquirer",
                "Company that takes over",
                "name",
                "Full legal name of the company that goes on and issues new shares: the "
                "transferee or amalgamated company. Quote a place where the name is followed by "
                "its role in brackets.",
                "Scheme of amalgamation with the Transferee Company or Amalgamated Company, which "
                "issues equity shares",
                "(transferee | amalgamated) & company & (amalgamation | merger | absorption)",
                _cue(
                    _SHORT_NAME + r"""\W{0,3}[(“"‘'][^|)]{0,60}?"""
                    r"(transferee|amalgamated|resulting|merged) compan"
                ),
            ),
        ),
    ),
    _scheme_dates(),
    Group(
        "Share exchange",
        "entitlement",
        (
            Field(
                "share_ratio",
                "New shares",
                "ratio",
                "Shares of the company that takes over for every number of shares held in the "
                "absorbed company. Quote from the number of new shares to the number held.",
                "Share exchange ratio: equity shares of the transferee company for every equity "
                "shares held in the transferor company",
                "share & exchange & ratio & every & (held | shares)",
                _cue(r"(?=\d)"),
                swap=True,
            ),
        ),
    ),
)

_DEMERGER = (
    Group(
        "Companies",
        "price",
        (
            Field(
                "company_name",
                "Company that splits",
                "name",
                "Full legal name of the demerged company, which gives away a business and whose "
                "shareholders get new shares. Quote a place where the name is followed by its role "
                "in brackets, or comes right after words such as “shareholders of”.",
                "Scheme of arrangement for the demerger of an undertaking of the Demerged Company",
                "(demerged | demerger) & company & scheme",
                _cue(_SHORT_NAME + r"""\W{0,3}[(“"‘'][^|)]{0,60}?(demerged|transferor) compan"""),
                before=_cue(r"(shareholders of|held in|undertaking of|demerger of)( the)?\s*$"),
            ),
            Field(
                "acquirer",
                "Company that gets the business",
                "name",
                "Full legal name of the resulting company, which gets the business and issues new "
                "shares. If there are several, the first one. Quote a place where the name is "
                "followed by its role in brackets, or comes right after words such as “shares of”.",
                "Demerger of the undertaking into the Resulting Company, which issues equity "
                "shares to the shareholders of the demerged company",
                "(resulting | demerger | demerged) & company & scheme & (into | shares)",
                _cue(_SHORT_NAME + r"""\W{0,3}[(“"‘'][^|)]{0,60}?(resulting|transferee) compan"""),
                before=_cue(r"(shares? of|\binto)( the)?\s*$"),
            ),
        ),
    ),
    _scheme_dates(),
    Group(
        "New shares",
        "entitlement",
        (
            Field(
                "share_ratio",
                "New shares",
                "ratio",
                "Shares of the resulting company for every number of shares held in the company "
                "that splits. If there are several resulting companies, the ratio of the first "
                "one. Quote from the number of new shares to the number held.",
                "Share entitlement ratio: equity shares of the resulting company for every equity "
                "shares held in the demerged company",
                "(entitlement | exchange | ratio | issue) & shares & (every | holding) & held",
                _cue(r"(?=\d)"),
                swap=True,
            ),
        ),
    ),
)


BUYBACK = Event(
    id="BUYBACK",
    name="Buyback",
    document="letter of offer for a share buyback in India",
    groups=_BUYBACK,
    order=("record_date", "open_date", "close_date", "payment_date"),
    needed=("company_name", "offer_price"),
    needed_text="the company and the buyback price",
    signs=_cue(r"buy-?\s?back (offer|regulations|entitlement|size)|offer to buy-?\s?back"),
    summary=(
        "[company_name] offers to buy back its shares at [offer_price] each.",
        "It buys up to [max_shares] shares.",
        "The total amount is up to [offer_size].",
        "Shareholders on [record_date] can take part.",
        "The offer is open from [open_date] to [close_date].",
        "Payment is due by [payment_date].",
        "Small shareholders are entitled to sell [small_ratio] shares held.",
        "All others are entitled to sell [general_ratio] shares held.",
    ),
)

OPEN_OFFER = Event(
    id="OPEN_OFFER",
    name="Open offer",
    document="letter of offer for an open offer (a takeover offer) to shareholders in India",
    groups=_OPEN_OFFER,
    order=("identified_date", "letter_date", "open_date", "close_date", "payment_date"),
    needed=("company_name", "offer_price"),
    needed_text="the target company and the offer price",
    signs=_cue(r"substantial acquisition of shares|open offer"),
    summary=(
        "Shareholders of [company_name] can sell their shares at [offer_price] each.",
        "The offer comes from [acquirer].",
        "It is for up to [max_shares] shares.",
        "That is [size_percent] of all shares.",
        "The total amount is up to [offer_size].",
        "The offer is open from [open_date] to [close_date].",
        "Payment is due by [payment_date].",
    ),
)

RIGHTS_ISSUE = Event(
    id="RIGHTS_ISSUE",
    name="Rights issue",
    document="letter of offer for a rights issue of shares in India",
    groups=_RIGHTS_ISSUE,
    order=("record_date", "open_date", "renounce_date", "close_date", "allotment_date"),
    needed=("company_name", "offer_price"),
    needed_text="the company and the issue price",
    signs=_cue(r"rights equity shares?|on a rights basis|rights entitlements?"),
    summary=(
        "[company_name] offers its shareholders new shares at [offer_price] each.",
        "They can buy [rights_ratio] shares held.",
        "Shareholders on [record_date] can take part.",
        "The company issues up to [max_shares] new shares.",
        "The total amount is up to [offer_size].",
        "The issue is open from [open_date] to [close_date].",
        "The rights can be sold on the stock exchange until [renounce_date].",
    ),
)

MERGER = Event(
    id="MERGER",
    name="Merger",
    document="stock exchange announcement or scheme document about a merger of companies in India",
    groups=_MERGER,
    order=(),
    needed=("company_name", "share_ratio"),
    needed_text="the company that is absorbed and the number of new shares",
    signs=_cue(r"amalgamation|merger by absorption|amalgamating company"),
    summary=(
        "[company_name] is absorbed by another company.",
        "The company that takes over is [acquirer].",
        "Shareholders get new shares: [share_ratio] shares held.",
        "The scheme counts from [appointed_date].",
        "It takes effect on [effective_date].",
        "Shareholders on [record_date] get the new shares.",
    ),
)

DEMERGER = Event(
    id="DEMERGER",
    name="Demerger",
    document="stock exchange announcement or scheme document about a demerger in India",
    groups=_DEMERGER,
    order=(),
    needed=("company_name", "share_ratio"),
    needed_text="the company that splits and the number of new shares",
    signs=_cue(r"demerge[rd]"),
    summary=(
        "[company_name] moves a business into another company.",
        "The business goes to [acquirer].",
        "Shareholders get new shares: [share_ratio] shares held.",
        "The scheme counts from [appointed_date].",
        "It takes effect on [effective_date].",
        "Shareholders on [record_date] get the new shares.",
    ),
)

EVENTS = {event.id: event for event in (BUYBACK, OPEN_OFFER, RIGHTS_ISSUE, MERGER, DEMERGER)}


def recognise(texts: Iterable[str]) -> Event | None:
    """What kind of filing this is, by the words on its first pages. None if that isn't clear.

    A letter often names other events too, such as an earlier buyback. So one kind has to be named
    at least three times as often as any other.
    """
    text = " ".join(texts)
    ranked = sorted(
        ((len(event.signs.findall(text)), event.id) for event in EVENTS.values()), reverse=True
    )
    (most, best), (second, _) = ranked[:2]
    return EVENTS[best] if most and most >= 3 * second else None
