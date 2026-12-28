"""A stand-in for Groq that knows the made-up letter in tests/files.

Run as a server it lets the browser tests use the real API, worker and database without a key.
"""

import json
import re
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


def answer(question: dict, company: str = "Banyan Looms Limited") -> dict:
    """The reply to one of CAACE's questions: every field its answer format asks for."""
    names = question["response_format"]["json_schema"]["schema"]["properties"]
    if list(names) == ["text"]:
        return completion(json.dumps({"text": SUMMARY}))
    terms = {}
    for name in names:
        value, quote = (text and text.format(company=company) for text in TERMS[name])
        terms[name] = {"quote": quote, "value": value}
    return completion(json.dumps(terms))


class Handler(BaseHTTPRequestHandler):
    refused: set[str] = set()

    def do_GET(self) -> None:
        self.reply(
            200,
            {
                "object": "list",
                "data": [{"id": "test/model", "object": "model", "created": 0, "owned_by": "test"}],
            },
        )

    def do_POST(self) -> None:
        question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = " ".join(question["messages"][1]["content"].split())
        found = re.search(r"Shareholder of (\S+ (?:Looms|Outage) Limited)", text)
        company = found[1] if found else "Banyan Looms Limited"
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
