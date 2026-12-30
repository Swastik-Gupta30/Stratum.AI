"""Signing in, and what each role may do."""

import io
import re

import psycopg
import pytest

from caace import users
from caace.auth import COOKIE

PASSWORD = "correct horse battery"
SOME_ID = "00000000-0000-0000-0000-000000000000"

PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/status"),
    ("GET", "/api/accuracy"),
    ("GET", "/api/session"),
    ("POST", "/api/session"),
    ("DELETE", "/api/session"),
    ("POST", "/api/calculator/buyback"),
}
ANALYSTS = {
    ("POST", "/api/filings"),
    ("POST", "/api/filings/{filing_id}/retry"),
    ("PUT", "/api/filings/{filing_id}/terms/{name}"),
    ("PUT", "/api/filings/{filing_id}/notes"),
    ("POST", "/api/filings/{filing_id}/terms/{name}/search"),
    ("POST", "/api/filings/{filing_id}/questions"),
    ("POST", "/api/filings/{filing_id}/checks/{rule_id}/audit"),
}
APPROVERS = {
    ("POST", "/api/filings/{filing_id}/approve"),
    ("POST", "/api/filings/{filing_id}/reject"),
    ("DELETE", "/api/lessons/{lesson_id}"),
}


def command(monkeypatch, *arguments: str, password: str = "") -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(password + "\n"))
    users.main(list(arguments))


@pytest.fixture
def priya(db, monkeypatch) -> dict[str, str]:
    command(monkeypatch, "add", "Priya", "Priya Shah", "analyst", password=PASSWORD)
    return {"username": "priya", "password": PASSWORD}


def routes() -> set[tuple[str, str]]:
    from caace.api import app

    return {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }


async def codes(client, wanted: set[tuple[str, str]]) -> dict[tuple[str, str], int]:
    """The answer of each route to a request that can only fail, so nothing is changed."""
    valid = {
        "/terms/{name}": {"version": 1, "value": "1", "reason": "r"},
        "/search": {"version": 1, "hint": "h"},
        "/questions": {"question": "q"},
        "/notes": {"version": 1, "notes": "n"},
        "/approve": {"version": 1, "investor": {}},
        "/reject": {"version": 1, "reason": "r"},
        "/outcome": {},
    }
    found = {}
    for method, path in wanted:
        url = path.format(
            filing_id=SOME_ID, lesson_id=0, number=1, name="offer_price", rule_id="NONE"
        )
        body = next((body for end, body in valid.items() if path.endswith(end)), None)
        options = (
            {"files": {"file": ("a.pdf", b"not a PDF")}}
            if (method, path) == ("POST", "/api/filings")
            else {"json": body}
        )
        found[method, path] = (await client.request(method, url, **options)).status_code
    return found


async def test_without_signing_in_only_the_public_routes_answer(visitor):
    assert PUBLIC < routes()
    assert set((await codes(visitor, routes() - PUBLIC)).values()) == {401}


async def test_a_viewer_can_only_look(as_role):
    # Every route that isn't listed above counts as looking, so a new one has to be listed.
    viewer = await as_role("VIEWER")
    looking = routes() - PUBLIC - ANALYSTS - APPROVERS
    assert {method for method, _ in looking} == {"GET", "POST"}
    assert [path for method, path in looking if method == "POST"] == [
        "/api/filings/{filing_id}/outcome"
    ]
    assert 403 not in (await codes(viewer, looking)).values()
    assert set((await codes(viewer, ANALYSTS | APPROVERS)).values()) == {403}


async def test_an_analyst_cannot_decide(as_role):
    analyst = await as_role("ANALYST")
    assert not {401, 403} & set((await codes(analyst, ANALYSTS)).values())
    assert set((await codes(analyst, APPROVERS)).values()) == {403}


async def test_an_approver_can_do_everything(as_role):
    approver = await as_role("APPROVER")
    assert not {401, 403} & set((await codes(approver, routes() - PUBLIC)).values())


async def test_signing_in_and_out(visitor, priya):
    assert (await visitor.get("/api/session")).json() == {"user": None, "accounts_exist": True}
    reply = await visitor.post("/api/session", json=priya | {"username": " Priya "})
    assert reply.json()["user"] | {"id": 0} == {
        "id": 0,
        "username": "priya",
        "name": "Priya Shah",
        "role": "ANALYST",
    }
    cookie = reply.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    assert "Secure" not in cookie  # this request came over plain http

    token = visitor.cookies[COOKIE]
    assert (await visitor.get("/api/filings")).status_code == 200
    await visitor.delete("/api/session")
    visitor.cookies.set(COOKIE, token)  # a copied cookie is worthless after signing out
    assert (await visitor.get("/api/filings")).status_code == 401


async def test_wrong_name_and_wrong_password_look_the_same(visitor, priya):
    replies = [
        await visitor.post("/api/session", json=priya | change)
        for change in ({"password": "wrong password"}, {"username": "nobody"})
    ]
    assert [reply.status_code for reply in replies] == [401, 401]
    assert replies[0].json() == replies[1].json()
    assert COOKIE not in visitor.cookies


async def test_a_session_ends(visitor, priya, db):
    await visitor.post("/api/session", json=priya)
    db.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert (await visitor.get("/api/filings")).status_code == 401


@pytest.mark.parametrize("change", ["disable", "password", "role"])
async def test_changing_an_account_signs_it_out(visitor, priya, monkeypatch, change):
    await visitor.post("/api/session", json=priya)
    new = "another long password"
    more = ["viewer"] if change == "role" else []
    command(monkeypatch, change, "priya", *more, password=new)
    assert (await visitor.get("/api/filings")).status_code == 401
    old, changed = [
        (await visitor.post("/api/session", json=priya | {"password": password})).json()
        for password in (PASSWORD, new)
    ]
    assert ("user" in old, "user" in changed) == {
        "disable": (False, False),
        "password": (False, True),
        "role": (True, False),
    }[change]
    if change == "role":
        assert old["user"]["role"] == "VIEWER"
    if change == "disable":
        command(monkeypatch, "enable", "priya")
        assert (await visitor.post("/api/session", json=priya)).status_code == 200


@pytest.mark.parametrize(
    ("arguments", "password", "message"),
    [
        (("add", "priya", "Someone Else", "VIEWER"), PASSWORD, "already an account"),
        (("add", "a b", "Name", "VIEWER"), PASSWORD, "A username has"),
        (("add", "anil", " ", "VIEWER"), PASSWORD, "the name can't be empty"),
        (("add", "anil", "Anil", "VIEWER"), "short", "at least 10"),
        (("role", "nobody", "VIEWER"), "", "no account named"),
    ],
)
def test_the_command_refuses_bad_accounts(priya, db, monkeypatch, arguments, password, message):
    with pytest.raises(SystemExit, match=re.escape(message)):
        command(monkeypatch, *arguments, password=password)
    assert db.execute("SELECT count(*) FROM users").fetchone() == (1,)


async def test_the_site_can_say_that_no_account_exists_yet(visitor):
    assert (await visitor.get("/api/session")).json() == {"user": None, "accounts_exist": False}


def test_passwords_and_sessions_are_not_stored_readably(priya, db):
    (stored,) = db.execute("SELECT password_hash FROM users").fetchone()
    assert PASSWORD not in stored
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE users SET role = 'ADMIN'")
