"""A stand-in for Groq that knows the made-up letter in tests/files.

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


# What a good AI writes for the report: codes instead of values.
SUMMARY = (
    "[company_name] wants to buy back up to [max_shares] shares and pays [offer_price] for each."
)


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
RULE_POINTS = {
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
    if "promoters" in question:
        return [PROMOTERS]
    if "invent" in question:  # the quote is real, the number isn't
        return [PROMOTERS, PROMOTERS | {"text": "They hold 61% of the shares."}]
    if "doubt" in question:
        return [PROMOTERS | {"text": "Doubtful: they will take part."}]
    return []


def answer(question: dict, company: str = "Banyan Looms Limited") -> dict:
    """The reply to one of CAACE's questions: every field its answer format asks for."""
    asked = question["response_format"]["json_schema"]
    names, text = asked["schema"]["properties"], question["messages"][1]["content"]
    if asked["name"] == "Summary":
        return completion(json.dumps({"text": SUMMARY}))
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
            return completion(json.dumps({"points": points}))
        points = points_about(text.split("<question>")[1].split("</question>")[0])
        if asked["name"] == "Explained":
            return completion(json.dumps({"points": points}))
        move = {"tool": "answer", "words": None, "page": None, "points": points}
        if "Moves left: 3" in text and points:
            move |= {"tool": "search", "words": "intention to participate", "points": None}
        return completion(json.dumps(move))
    if asked["name"] == "Move":
        return completion(json.dumps(next_move(text)))
    terms = {}
    for name in names:
        value, quote = (text and text.format(company=company) for text in TERMS[name])
        terms[name] = {"quote": quote, "value": value}
    if "Second Looms" in company and "size_percent" in terms:  # wrong too, but told apart
        terms["size_percent"] = {"quote": "represents 9.28% of the capital", "value": "9.28%"}
    return completion(json.dumps(terms))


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
        text = " ".join(question["messages"][1]["content"].split())
        found = re.search(r"Shareholder of (\S+ (?:Looms|Outage) Limited)", text)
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
            self.reply(200, answer(question, company))

    def reply(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
