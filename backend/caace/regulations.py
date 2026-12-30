"""SEBI's own words behind the checks in `rules`, and their explanation in plain words.

The text is official, so it is always shown. The explanation is the AI's. Each of its statements
needs a quote from this text, and passes the same checks as an answer about a filing.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from caace import ai, ask
from caace.pdf import Page
from caace.review import Connection
from caace.rules import CAPITAL_ISSUES, Rule, rule_of


@dataclass(frozen=True)
class Provision:
    reference: str
    page: int  # of the PDF
    text: str  # without the marks and footnotes of earlier amendments
    url: str = ""  # only if it isn't in the same PDF as the rule itself


_WORKING_DAY = Provision(
    "2(i)(s)", 4, "s) ‘working day’ means any working day of the Board."
)  # "the Board" is SEBI

_TAKEOVER_WORKING_DAY = Provision(
    "2(1)(zf)", 8, "“working day” means any working day of the Board."
)

PROVISIONS = {
    "BUYBACK-LETTER": [
        Provision(
            "8(i)(a)",
            14,
            "8. (i) The company shall, within two working days from the record date, file the "
            "following in electronic mode with the Board: a) a letter of offer, containing the "
            "disclosures as specified in Schedule III, through a merchant banker who is not an "
            "associate of the company.",
        ),
        Provision(
            "9(ii)",
            15,  # its explanation is at the top of page 16
            "(ii) The letter of offer along with the tender form shall be dispatched to the "
            "securities holders who are eligible to participate in the buy-back offer. "
            "Explanation: The public announcement shall disclose that the dispatch of the letter "
            "of offer, shall be through electronic mode in accordance with the provisions of the "
            "Companies Act, within two working days from the record date and that in the case of "
            "receipt of a request from any shareholder to receive a copy of the letter of offer "
            "in physical form, the same shall be provided.",
        ),
        _WORKING_DAY,
    ],
    "BUYBACK-OPENING": [
        Provision(
            "9(v)",
            16,
            "(v) The date of the opening of the offer shall be not later than four working days "
            "from the record date.",
        ),
        _WORKING_DAY,
    ],
    "BUYBACK-WINDOW": [
        Provision(
            "9(vi)",
            16,
            "(vi) The offer for buy-back shall remain open for a period of five working days.",
        ),
        _WORKING_DAY,
    ],
    "BUYBACK-SIZE": [
        Provision(
            "4(i)",
            5,
            "4. (i) The maximum limit of any buy-back shall be twenty-five per cent or less of the "
            "aggregate of paid-up capital and free reserves of the company, based on the "
            "standalone or consolidated financial statements of the company, whichever sets out a "
            "lower amount: Explanation: In respect of the number of equity shares bought back in "
            "any financial year, the maximum limit shall be twenty-five per cent and be construed "
            "with respect to the total paid-up equity share capital of the company in that "
            "financial year.",
        ),
    ],
    "OPEN-OFFER-SIZE": [
        Provision(
            "7(1)",
            17,
            "7. (1) The open offer for acquiring shares to be made by the acquirer and persons "
            "acting in concert with him under regulation 3 and regulation 4 shall be for at least "
            "twenty six per cent of total shares of the target company, as of tenth working day "
            "from the closure of the tendering period:",
        ),
        Provision(
            "7(2)",
            17,  # and the top of page 18
            "(2) The open offer made under regulation 6 shall be for acquisition of at least such "
            "number of shares as would entitle the holder thereof to exercise an additional ten "
            "per cent of the voting rights in the target company, and shall not exceed such number "
            "of shares as would result in the post-acquisition holding of the acquirer and persons "
            "acting in concert with him exceeding the maximum permissible non-public shareholding "
            "applicable to such target company:",
        ),
        _TAKEOVER_WORKING_DAY,
    ],
    "OPEN-OFFER-IDENTIFIED": [
        Provision(
            "2(1)(k)",
            3,
            "(k) “identified date” means the date falling on the tenth working day prior to the "
            "commencement of the tendering period, for the purposes of determining the "
            "shareholders to whom the letter of offer shall be sent;",
        ),
        _TAKEOVER_WORKING_DAY,
    ],
    "OPEN-OFFER-WINDOW": [
        Provision(
            "18(8)",
            55,
            "(8) The tendering period shall start not later than twelve working days from date of "
            "receipt of comments from the Board under sub-regulation (4) of regulation 16 and "
            "shall remain open for ten working days.",
        ),
        _TAKEOVER_WORKING_DAY,
    ],
    "OPEN-OFFER-PAYMENT": [
        Provision(
            "18(10)",
            55,
            "(10) The acquirer shall, within ten working days from the last date of the tendering "
            "period, complete all requirements under these regulations and other applicable law "
            "relating to the open offer including payment of consideration to the shareholders "
            "who have accepted the open offer.",
        ),
        _TAKEOVER_WORKING_DAY,
    ],
    "OPEN-OFFER-PRICE": [
        Provision(
            "8(2)(a)",
            20,
            "the offer price shall be the highest of,— (a) the highest negotiated price per share "
            "of the target company for any acquisition under the agreement attracting the "
            "obligation to make a public announcement of an open offer;",
        ),
        Provision(
            "8(2)(d)",
            21,
            "(d) the volume-weighted average market price of such shares for a period of sixty "
            "trading days immediately preceding the date of the public announcement as traded on "
            "the stock exchange where the maximum volume of trading in the shares of the target "
            "company are recorded during such period, provided such shares are frequently traded;",
        ),
    ],
    "RIGHTS-PERIOD": [
        Provision(
            "Chapter 2, paragraph 1.6",
            8,
            "1.6. In terms of Regulation 87 of SEBI ICDR Regulations and in view of the revised "
            "timelines, it is being specified that Rights Issue shall be kept open for "
            "subscription for a minimum period of seven days and for a maximum period of thirty "
            "days.",
        ),
    ],
    "RIGHTS-TRADING": [
        Provision(
            "Chapter 2, paragraph 1.9.1",
            9,
            "Trading in REs on the secondary market platform of stock exchanges shall commence "
            "along with the opening of the issue and shall be closed at least three working days "
            "prior to the closure of the rights issue.",
        ),
        Provision(
            "Capital Issues Regulations 2018, 2(1)(mmm)",
            12,
            "(mmm) “working day” means all days on which commercial banks in the city as specified "
            "in the offer document are open for business;",
            CAPITAL_ISSUES,
        ),
    ],
}

ATTEMPTS = 2

THE_BOARD = "“The Board” is SEBI.\n\n"  # for the critic

# Only beside a text that says it: elsewhere the AI took it for the company's own board.
_THE_BOARD_NOTE = (
    "\n(“The Board” in this text is SEBI. Say SEBI in your sentence, but copy the quote unchanged.)"
)

_SYSTEM = """\
You explain a rule of SEBI, India's securities regulator, to a shareholder who isn't a lawyer. \
You get the official text of the rule.

Give one to four points. Each has:
- quote: one unbroken piece of the official text that says what the point says. Copy it \
character for character.
- text: one short sentence in plain, everyday words, saying only what that quote says. Every \
number in it must be in its quote too.

Start with what the company must do. Explain a legal term only if the text itself explains it. \
Add nothing from your own knowledge, no advice and no opinion on any company."""


class SourceText(BaseModel):
    reference: str
    text: str
    url: str


class ExplanationPoint(BaseModel):
    text: str
    quote: str
    reference: str
    url: str
    doubt: str | None


class Explanation(BaseModel):
    points: list[ExplanationPoint]
    problem: str | None  # why there is no explanation, or why something is missing from it
    sources: list[SourceText]


async def explain(connection: Connection, rule_id: str) -> Explanation | None:
    """None if there is no such rule. The official text is there even if the AI fails."""
    rule = rule_of(rule_id)
    if rule is None:
        return None
    provisions = PROVISIONS[rule_id]
    # To the quote check, each provision is a page of its own.
    pages = [Page(at, provision.text, []) for at, provision in enumerate(provisions)]
    points: list[ExplanationPoint] = []
    problem: str | None = None
    try:
        proven, problem = await _explain(connection, rule.title, pages)
        for point in proven:
            source = provisions[point.page]
            points.append(
                ExplanationPoint(
                    text=point.text,
                    quote=point.quote,
                    reference=source.reference,
                    url=url_of(rule, source),
                    doubt=point.doubt,
                )
            )
    except ai.AIError as error:
        problem = str(error)
    return Explanation(
        points=points,
        problem=problem,
        sources=[
            SourceText(reference=source.reference, text=source.text, url=url_of(rule, source))
            for source in provisions
        ],
    )


async def _explain(
    connection: Connection, title: str, pages: list[Page]
) -> tuple[list[ask.Point], str | None]:
    question = f"The rule: {title}\n\n{as_texts(pages)}"
    proven: list[ask.Point] = []
    problems: list[str] = []
    for _ in range(ATTEMPTS):
        reply = await ai.ask(
            connection, _SYSTEM, question, ask.Explained, max_tokens=ask.ANSWER_TOKENS
        )
        now, problems_now = ask.prove_all(reply.points, pages)
        if len(now) >= len(proven):  # a later try may prove less than an earlier one
            proven, problems = now, problems_now
        if proven and not problems:
            break
        question += "\n\nYour last points can't all be used. " + " ".join(problems_now)
    proven = await ask.criticise(connection, proven, pages, THE_BOARD)
    if not proven:
        return [], "The AI's explanation couldn't be proven, so it isn't shown."
    return proven, "Part of the AI's explanation couldn't be proven, so it was left out." if (
        problems
    ) else None


def as_texts(pages: list[Page]) -> str:
    """The provisions, each as a page, for a question to the AI."""
    return "\n\n".join(
        f"<text>\n{page.text}\n</text>" + (_THE_BOARD_NOTE if "the Board" in page.text else "")
        for page in pages
    )


def url_of(rule: Rule, provision: Provision) -> str:
    return f"{provision.url or rule.url}#page={provision.page}"
