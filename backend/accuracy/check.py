"""Read the real filings in filings.json with the running app and compare with the answers that
were read from the PDFs by hand.

    docker compose up -d
    python backend/accuracy/check.py

It asks for an account with the Analyst role, or takes CAACE_USER and CAACE_PASSWORD.

It uses the real AI, so it needs a working GROQ_API_KEY. Filings that were already read are
compared again without new AI calls. The PDFs are downloaded to samples/, which git ignores.
"""

import getpass
import hashlib
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8100"
FILINGS = json.loads((Path(__file__).parent / "filings.json").read_text(encoding="utf-8"))
SAMPLES = Path(__file__).parents[2] / "samples"
caace = urllib.request.build_opener(  # keeps the session cookie, and only for CAACE
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)


def sign_in() -> None:
    given = {
        "username": os.environ.get("CAACE_USER") or input("Username: "),
        "password": os.environ.get("CAACE_PASSWORD") or getpass.getpass(),
    }
    request = urllib.request.Request(
        f"{API}/api/session",
        data=json.dumps(given).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        caace.open(request)
    except urllib.error.HTTPError as error:
        sys.exit(json.load(error)["detail"])


def get_pdf(name: str, url: str, sha256: str) -> bytes:
    file = SAMPLES / name / "letter.pdf"
    if not file.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(urllib.request.urlopen(request, timeout=120).read())
    content = file.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        sys.exit(f"{file} isn't the file the answers were read from.")
    return content


def upload(name: str, content: bytes) -> str:
    boundary = uuid.uuid4().hex
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}.pdf"'
        "\r\nContent-Type: application/pdf\r\n\r\n"
    )
    request = urllib.request.Request(
        f"{API}/api/filings",
        data=head.encode() + content + f"\r\n--{boundary}--\r\n".encode(),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        return json.load(caace.open(request))["id"]
    except urllib.error.HTTPError as error:
        if error.code != 409:
            raise
        return json.load(error)["detail"]["filing_id"]  # uploaded before


def wait_for(filing_id: str) -> dict:
    while True:
        filing = json.load(caace.open(f"{API}/api/filings/{filing_id}"))
        if filing["status"] not in ("QUEUED", "PARSING", "EXTRACTING", "CHECKING"):
            return filing
        time.sleep(2)


def main() -> None:
    sign_in()
    ids = {
        name: upload(name, get_pdf(name, given["url"], given["sha256"]))
        for name, given in FILINGS.items()
    }
    verified = total = wrong = 0
    for name, given in FILINGS.items():
        filing = wait_for(ids[name])
        print(f"\n{name}: {filing['failure_reason'] or filing['status']}")
        terms = {term["name"]: term for group in filing["groups"] for term in group["terms"]}
        for field, answer in given["terms"].items():
            total += 1
            term = terms.get(field, {"status": "missing", "value": None, "note": None})
            same = (term["value"] or "").casefold() == answer.casefold()
            if term["status"] == "VERIFIED" and same:
                verified += 1
                continue
            wrong += term["status"] == "VERIFIED"
            verdict = "WRONG" if term["status"] == "VERIFIED" else term["status"]
            print(f"  {verdict:12}{field}: {term['value']} (answer: {answer}) {term['note'] or ''}")
    print(f"\n{verified} of {total} terms are right and Verified. {wrong} are wrong but Verified.")
    sys.exit(wrong > 0)


if __name__ == "__main__":
    main()
