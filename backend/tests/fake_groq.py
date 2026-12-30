"""A stand-in for Groq and Cohere that knows the made-up filings in tests/files.

Run as a server it lets the browser tests use the real API, worker and database without a key.
"""

import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# value, quote. What a good AI answers for tests/files/letter.pdf, apart from two terms.
TERMS: dict[str, tuple[str | None, str | None]] = {
    "company_name": ("{company}", "Equity Shareholder of {company} (the “Company”)"),
    "offer_price": ("₹ 640/-", "AT A PRICE OF ₹ 640/-"),
    "max_shares": (
        "12,50,000",
        "UP TO 12,50,000 (TWELVE LAKH FIFTY THOUSAND) FULLY PAID-UP EQUITY SHARES",
    ),
    "offer_size": ("₹ 80 CRORE", "AGGREGATE CONSIDERATION OF UP TO ₹ 80 CRORE"),
    # This quote is made up: the letter says 9.72%.
    "size_percent": ("9.27%", "represents 9.27% of the total paid-up capital and free reserves"),
    "record_date": (
        "March 9, 2027",
        "Record Date for determining the Buyback Entitlement and the names of Eligible Shareholders | March 9, 2027",
    ),
    "letter_date": ("March 11, 2027", "Last date for dispatch of Letter of Offer | March 11, 2027"),
    "open_date": ("March 15, 2027", "Buyback Window Opening Date | March 15, 2027"),
    "close_date": ("March 19, 2027", "Buyback Window Closing Date | March 19, 2027"),
    "payment_date": (
        "March 30, 2027",
        "Last date of payment of consideration to Eligible Shareholders who participated in the Buyback | March 30, 2027",
    ),
    "small_ratio": (
        "4 Equity Shares for every 33",
        "Reserved category for Small Shareholders | 4 Equity Shares for every 33",
    ),
    "general_ratio": (
        "7 Equity Shares for every 250",
        "General category for all other Eligible Shareholders | 7 Equity Shares for every 250",
    ),
    "record_price": (None, None),
    "promoters_participate": (
        "No",
        "Promoter Group of the Company have expressed their intention to not participate in the Buyback",
    ),
}

OPEN_OFFER: dict[str, tuple[str | None, str | None]] = {
    "company_name": ("{company}", "Public Shareholder of {company} (“Target Company”)"),
    "acquirer": (
        "Neem Holdings Private Limited",
        "OPEN OFFER by Neem Holdings Private Limited (“Acquirer”)",
    ),
    "offer_price": ("₹ 150.00", "at an offer price of ₹ 150.00"),
    "max_shares": (
        "26,00,000",
        "to acquire up to 26,00,000 (Twenty-Six Lakh) fully paid-up equity shares",
    ),
    "size_percent": (
        "26.00%",
        "representing 26.00% of the Voting Share Capital of the Target Company",
    ),
    "offer_size": (
        "₹ 39,00,00,000",
        "the maximum consideration payable by the Acquirer is ₹ 39,00,00,000",
    ),
    "identified_date": (
        "Monday, May 31, 2027",
        "Identified Date for determining the Public Shareholders to whom the Letter of Offer shall be sent | Friday, May 14, 2027 | Monday, May 31, 2027",
    ),
    "letter_date": (
        "Monday, June 7, 2027",
        "Last date by which the Letter of Offer is to be dispatched to the Public Shareholders | Friday, May 21, 2027 | Monday, June 7, 2027",
    ),
    "open_date": (
        "Monday, June 14, 2027",
        "Date of commencement of the Tendering Period (Offer Opening Date) | Friday, May 28, 2027 | Monday, June 14, 2027",
    ),
    # This is the first plan, not the revised date. The quote check has to notice.
    "close_date": (
        "Thursday, June 10, 2027",
        "Date of closure of the Tendering Period (Offer Closing Date) | Thursday, June 10, 2027",
    ),
    "payment_date": (
        "Monday, July 12, 2027",
        "completion of payment of consideration to the Public Shareholders | Friday, June 25, 2027 | Monday, July 12, 2027",
    ),
    "negotiated_price": (
        "145.00",
        "The highest negotiated price per share of the Target Company for any acquisition under the agreement attracting the obligation to make a public announcement of an open offer | 145.00",
    ),
    "average_price": (
        "138.40",
        "The volume-weighted average market price of the shares for a period of sixty trading days immediately preceding the date of the Public Announcement | 138.40",
    ),
}
RIGHTS_ISSUE: dict[str, tuple[str | None, str | None]] = {
    "company_name": (
        "{company}",
        "Eligible Equity Shareholders of {company} (“our Company” or the “Issuer”)",
    ),
    "offer_price": ("₹ 80", "FOR CASH AT A PRICE OF ₹ 80 PER RIGHTS EQUITY SHARE"),
    "max_shares": ("25,00,000", "ISSUE OF UP TO 25,00,000 FULLY PAID-UP EQUITY SHARES"),
    "offer_size": ("₹ 20 CRORE", "AGGREGATING UP TO ₹ 20 CRORE ON A RIGHTS BASIS"),
    "record_date": ("JUNE 4, 2027", "ON THE RECORD DATE, THAT IS ON FRIDAY, JUNE 4, 2027"),
    "open_date": ("Monday, June 14, 2027", "Issue Opening Date | Monday, June 14, 2027"),
    "renounce_date": (
        "Wednesday, June 23, 2027",
        "Last date for On Market Renunciation of Rights Entitlements | Wednesday, June 23, 2027",
    ),
    "close_date": ("Monday, June 28, 2027", "Issue Closing Date | Monday, June 28, 2027"),
    "allotment_date": (
        "Tuesday, June 29, 2027",
        "Date of Allotment of the Rights Equity Shares (on or about) | Tuesday, June 29, 2027",
    ),
    "rights_ratio": (
        "1 RIGHTS EQUITY SHARE FOR EVERY 4 FULLY PAID-UP EQUITY SHARES",
        "IN THE RATIO OF 1 RIGHTS EQUITY SHARE FOR EVERY 4 FULLY PAID-UP EQUITY SHARES HELD",
    ),
}
MERGER: dict[str, tuple[str | None, str | None]] = {
    "company_name": (
        "{company}",
        "Scheme of Amalgamation of {company} (“Transferor Company”)",
    ),
    "acquirer": ("Neem Power Limited", "with Neem Power Limited (“Transferee Company”)"),
    "appointed_date": ("April 1, 2027", "The Appointed Date of the Scheme is April 1, 2027"),
    "effective_date": (None, None),
    "record_date": (None, None),
    "share_ratio": (
        "15 (Fifteen) fully paid-up equity shares for every 100",
        "15 (Fifteen) fully paid-up equity shares of face value of ₹ 2 each of the Transferee Company for every 100 (One Hundred) fully paid-up equity shares",
    ),
}
DEMERGER: dict[str, tuple[str | None, str | None]] = {
    "company_name": ("{company}", "packaging business of {company} (“Demerged Company”)"),
    "acquirer": (
        "Neem Packaging Limited",
        "into Neem Packaging Limited (“Resulting Company”)",
    ),
    "appointed_date": ("April 1, 2027", "The Appointed Date of the Scheme is April 1, 2027"),
    "effective_date": ("June 1, 2027", "The Scheme has become effective from June 1, 2027"),
    "record_date": ("June 11, 2027", "has fixed Friday, June 11, 2027 as the Record Date"),
    "share_ratio": (
        "1 (One) equity share for every 5",
        "1 (One) equity share of face value of ₹ 10 each of the Resulting Company for every 5 (Five) equity shares",
    ),
}
FILINGS = {
    "letter": TERMS,
    "open-offer": OPEN_OFFER,
    "rights-issue": RIGHTS_ISSUE,
    "merger": MERGER,
    "demerger": DEMERGER,
}


def answers_for(names: list[str], text: str, company: str) -> dict[str, tuple[str, str]]:
    """The answers for the filing these passages are from: the one with most of the quotes."""
    text = " ".join(text.split())

    def found(terms: dict[str, tuple[str | None, str | None]]) -> int:
        return sum(
            (terms[name][1] or "?").format(company=company) in text
            for name in names
            if name in terms
        )

    best = max(FILINGS.values(), key=found)
    return best if found(best) or COMPANY.search(text) else {}  # {}: some other document


# What a good AI writes for the report: codes instead of values. By a term only that type has.
SUMMARY = (
    "[company_name] wants to buy back up to [max_shares] shares and pays [offer_price] for each."
)
SUMMARIES = {
    "acquirer] is the Acquirer": "[acquirer] offers [offer_price] for each share of [company_name].",
    "rights_ratio": "Shareholders of [company_name] can buy [rights_ratio] shares held.",
    "takes over": "[acquirer] takes over [company_name] and gives [share_ratio] shares held.",
    "gets the business": "[company_name] splits. Its shareholders get [share_ratio] shares held.",
}


def completion(content: str | None) -> dict:
    return {
        "id": "1",
        "object": "chat.completion",
        "created": 0,
        "model": "test/model",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
    }


FOUND_LATER = {
    "size_percent": {
        "value": "9.72%",
        "quote": "The Buyback Offer Size represents 9.72% and 8.15% of the aggregate of the total paid-up share capital and free reserves",
    },
    "record_price": {
        "value": "₹ 512.35",
        "quote": "the closing price on NSE, the stock exchange having the highest trading volume, was ₹ 512.35 per Equity Share",
    },
}


def next_move(text: str) -> dict:
    """Search, then open a page, then give the right answer for what the first reading missed."""
    move = {"tool": "search", "words": "free reserves standalone", "page": None, "terms": None}
    if "Moves left: 2" in text:
        return move | {"tool": "open_page", "words": None, "page": 1}
    if "Moves left: 1" in text:
        nothing = {"value": None, "quote": None}
        asked = re.findall(r"<term name=(\w+)>", text)
        found = {name: FOUND_LATER.get(name, nothing) for name in asked}
        return move | {"tool": "answer", "words": None, "terms": found}
    return move


PROMOTERS = {
    "quote": "have expressed their intention to not participate in the Buyback vide their letters dated February 25, 2027",
    "text": "No, the promoters said on February 25, 2027 that they won't take part.",
}
# What the auditor says about a buyback that isn't open for 5 working days. The first quote is only
# in the letter of a "… Long Looms Limited", see frontend/tests/agents.spec.js.
LONGER = [
    {
        "quote": "The Buyback Window stays open until March 24, 2027 because the depositories upgrade their systems",
        "text": "The window stays open until March 24, 2027 because the depositories upgrade their systems.",
    },
    {
        "quote": "shall remain open for a period of five working days",
        "text": "The rule asks for a period of 5 working days.",
    },
]
RULE_POINTS = {  # the first one whose words are in the text
    "remain open for ten": {
        "quote": "shall remain open for ten working days",
        "text": "The offer must stay open for 10 working days.",
    },
    "“identified date”": {
        "quote": "the tenth working day prior to the commencement of the tendering period",
        "text": "It is the 10th working day before the offer opens.",
    },
    "twenty six per cent": {
        "quote": "shall be for at least twenty six per cent of total shares of the target company",
        "text": "The offer must be for at least 26% of all shares.",
    },
    "including payment of consideration": {
        "quote": "within ten working days from the last date of the tendering period",
        "text": "Shareholders must be paid within 10 working days.",
    },
    "negotiated price": {
        "quote": "the offer price shall be the highest of",
        "text": "The offer price has to be the highest of several prices.",
    },
    "kept open for subscription": {
        "quote": "for a minimum period of seven days and for a maximum period of thirty days",
        "text": "The issue must stay open for 7 to 30 days.",
    },
    "Trading in REs": {
        "quote": "shall be closed at least three working days prior to the closure of the rights issue",
        "text": "Trading in the rights must end at least 3 working days before the issue closes.",
    },
    "remain open": {
        "quote": "shall remain open for a period of five working days",
        "text": "The offer must stay open for 5 working days.",
    },
    "date of the opening": {
        "quote": "not later than four working days from the record date",
        "text": "The offer must open within 4 working days of the record date.",
    },
    "maximum limit": {
        "quote": "The maximum limit of any buy-back shall be twenty-five per cent or less",
        "text": "A company may buy back at most 25% of its capital and free reserves.",
    },
    "Schedule III": {
        "quote": "within two working days from the record date",
        "text": "The company has 2 working days after the record date.",
    },
}


def doubt(why: str, contradicts: bool = True) -> dict:
    return {"why": why, "contradicts": contradicts}


def points_about(question: str) -> list[dict]:
    """The agent's answer to a question. What it says depends on a word in the question."""
    if "How long is the buyback open" in question:  # the auditor's own question
        return LONGER
    if "promoters" in question:
        return [PROMOTERS]
    if "invent" in question:  # the quote is real, the number isn't
        return [PROMOTERS, PROMOTERS | {"text": "They hold 61% of the shares."}]
    if "doubt" in question:
        return [PROMOTERS | {"text": "Doubtful: they will take part."}]
    return []


COMPANY = re.compile(r"(\S+ (?:Looms|Outage|Mills|Foods|Cables|Paper) Limited)")


def answer(question: dict) -> dict:
    """The reply to one of CAACE's questions: every field its answer format asks for."""
    found = COMPANY.search(" ".join(question["messages"][1]["content"].split()))
    company = found[1] if found else "Banyan Looms Limited"
    asked = question["response_format"]["json_schema"]
    names, text = asked["schema"]["properties"], question["messages"][1]["content"]
    if asked["name"] == "Summary":
        texts = [summary for words, summary in SUMMARIES.items() if words in text]
        return completion(json.dumps({"text": [*texts, SUMMARY][0]}))
    if asked["name"] == "Searches":
        return completion(json.dumps({"searches": ["Intention to participate in the Buyback"]}))
    if asked["name"] == "Doubts":
        doubts = dict.fromkeys(names)
        for name in names:
            if f"<{name}>\nStatement: Doubtful" in text:
                doubts[name] = doubt("The quote says the opposite.")
        if "Doubt Looms" in text and "record_date" in names:
            doubts["record_date"] = doubt("This is another date.")
        return completion(json.dumps(doubts))
    if asked["name"] == "Orders":
        # Only a second look at this value is worth it. See `terms` below.
        orders = {
            name: {"instruction": "The filing doesn't settle this.", "look_again": False}
            for name in names
        }
        if "9.28%" in text:
            orders["size_percent"] = {"instruction": "Look near “represents”.", "look_again": True}
        return completion(json.dumps(orders))
    if asked["name"] in ("NextMove", "Explained"):
        if "<question>" not in text:
            points = [point for words, point in RULE_POINTS.items() if words in text]
            return completion(json.dumps({"points": points[:1]}))
        points = points_about(text.split("<question>")[1].split("</question>")[0])
        if asked["name"] == "Explained":
            return completion(json.dumps({"points": points}))
        move = {"tool": "answer", "words": None, "page": None, "points": points}
        if "Moves left: 3" in text and points:
            move |= {"tool": "search", "words": "intention to participate", "points": None}
        return completion(json.dumps(move))
    if asked["name"] == "Move":
        return completion(json.dumps(next_move(text)))
    terms, answers = {}, answers_for(list(names), text, company)
    for name in names:
        answer = answers.get(name, (None, None))
        value, quote = (part and part.format(company=company) for part in answer)
        terms[name] = {"quote": quote, "value": value}
    if "Long Looms" in company and "close_date" in terms:
        quote = "Buyback Window Closing Date | March 24, 2027"
        terms["close_date"] = {"quote": quote, "value": "March 24, 2027"}
    if "Second Looms" in company and "size_percent" in terms:  # wrong too, but told apart
        terms["size_percent"] = {"quote": "represents 9.28% of the capital", "value": "9.28%"}
    return completion(json.dumps(terms))


def rerank(question: dict) -> dict:
    """Cohere's reply: the texts with most words of the query come first."""
    words = set(re.findall(r"\w+", question["query"].lower()))
    results = [
        {"index": place, "relevance_score": len(words & set(re.findall(r"\w+", text.lower())))}
        for place, text in enumerate(question["documents"])
    ]
    results.sort(key=lambda result: -result["relevance_score"])
    return {"results": results, "meta": {"billed_units": {"input_tokens": 100}}}


class Handler(BaseHTTPRequestHandler):
    refused: set[str] = set()

    def do_GET(self) -> None:
        self.reply(
            200,
            {
                "object": "list",
                "data": [
                    {"id": name, "object": "model", "created": 0, "owned_by": "test"}
                    for name in ("test/model", "test/critic")
                ],
            },
        )

    def do_POST(self) -> None:
        question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v2/rerank":
            # So that a test can see what happens without Cohere.
            limited = "without Cohere" in question["query"]
            self.reply(429, {"message": "limit"}) if limited else self.reply(200, rerank(question))
            return
        text = " ".join(question["messages"][1]["content"].split())
        found = COMPANY.search(text)
        company = found[1] if found else "Banyan Looms Limited"
        if "Slow Looms" in text:  # so that a test can watch the agents at work
            time.sleep(1.5)
        summary = question["response_format"]["json_schema"]["name"] == "Summary"
        if summary and "Invented Looms" in text:  # a report must never show this number
            invented = "The company pays 641 rupees for each share."
            self.reply(200, completion(json.dumps({"text": invented})))
            return
        # "… Outage Limited" fails once, so a test can see the failure and then try again.
        if "Outage" in company and company not in self.refused:
            self.refused.add(company)
            self.reply(401, {"error": {"message": "Invalid API Key"}})
        else:
            self.reply(200, answer(question))

    def reply(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
