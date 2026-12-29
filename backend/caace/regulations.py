"""SEBI's own words behind the checks in `rules`, and their explanation in plain words.

The text is official, so it is always shown. The explanation is the AI's. Each of its statements
needs a quote from this text, and passes the same checks as an answer about a filing.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from caace import ai, ask
from caace.pdf import Page
from caace.review import Connection
from caace.rules import REGULATIONS, RULES


@dataclass(frozen=True)
class Provision:
    reference: str
    page: int  # of the PDF behind REGULATIONS
    text: str  # without the marks and footnotes of earlier amendments


_WORKING_DAY = Provision(
    "2(i)(s)", 4, "s) ‘working day’ means any working day of the Board."
)  # "the Board" is SEBI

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
}

ATTEMPTS = 2

# Only beside a text that says it: elsewhere the AI took it for the company's own board.
_THE_BOARD = (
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
    title = next((rule.title for rule in RULES if rule.id == rule_id), None)
    if title is None:
        return None
    provisions = PROVISIONS[rule_id]
    # To the quote check, each provision is a page of its own.
    pages = [Page(at, provision.text, []) for at, provision in enumerate(provisions)]
    points: list[ExplanationPoint] = []
    problem: str | None = None
    try:
        proven, problem = await _explain(connection, title, pages)
        for point in proven:
            source = provisions[point.page]
            points.append(
                ExplanationPoint(
                    text=point.text,
                    quote=point.quote,
                    reference=source.reference,
                    url=_url(source),
                    doubt=point.doubt,
                )
            )
    except ai.AIError as error:
        problem = str(error)
    return Explanation(
        points=points,
        problem=problem,
        sources=[
            SourceText(reference=source.reference, text=source.text, url=_url(source))
            for source in provisions
        ],
    )


async def _explain(
    connection: Connection, title: str, pages: list[Page]
) -> tuple[list[ask.Point], str | None]:
    question = f"The rule: {title}\n\n" + "\n\n".join(
        f"<text>\n{page.text}\n</text>" + (_THE_BOARD if "the Board" in page.text else "")
        for page in pages
    )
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
    proven = await ask.criticise(connection, proven, pages, "“The Board” is SEBI.\n\n")
    if not proven:
        return [], "The AI's explanation couldn't be proven, so it isn't shown."
    return proven, "Part of the AI's explanation couldn't be proven, so it was left out." if (
        problems
    ) else None


def _url(provision: Provision) -> str:
    return f"{REGULATIONS}#page={provision.page}"
