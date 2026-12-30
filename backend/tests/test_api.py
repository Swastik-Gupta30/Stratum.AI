import httpx
import psycopg
import pytest
from pydantic import SecretStr

from caace.buyback import BuybackInput
from caace.config import get_settings
from tests.test_buyback import INFOSYS, ONLY_CHECKS


def models(*names: str) -> httpx.Response:
    data = [{"id": n, "object": "model", "created": 0, "owned_by": "test"} for n in names]
    return httpx.Response(200, json={"object": "list", "data": data})


MODEL_FOUND = models("other/model", "test/model", "test/critic")


def add_worker(db, heartbeat_age: str) -> None:
    db.execute(
        "INSERT INTO procrastinate_workers (last_heartbeat) VALUES (now() - %s::interval)",
        [heartbeat_age],
    )


def add_filing(db, digit: str, **values) -> None:
    row = {"filename": "f.pdf", "sha256": digit * 64, "event_type": "BUYBACK", "page_count": 1}
    row |= values
    db.execute(
        f"INSERT INTO filings ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
        list(row.values()),
    )


async def services(api) -> dict[str, dict]:
    reply = (await api.get("/api/status")).json()
    assert reply["ok"] == all(s["ok"] for s in reply["services"])
    return {s["id"]: s for s in reply["services"]}


async def test_all_services_working(api, db, groq_replies):
    add_worker(db, "5 seconds")
    groq_replies.append(MODEL_FOUND)
    found = await services(api)
    assert all(s["ok"] for s in found.values())
    assert "test/rerank of Cohere" in found["ai"]["message"]


async def test_says_when_cohere_is_not_set_up(api, db, groq_replies, monkeypatch):
    monkeypatch.setattr(get_settings(), "cohere_api_key", SecretStr(""))
    groq_replies.append(MODEL_FOUND)
    ai = (await services(api))["ai"]
    assert ai["ok"] and "Without a COHERE_API_KEY" in ai["message"]


@pytest.mark.parametrize("heartbeat_age", [None, "31 seconds"])
async def test_reports_a_stopped_worker(api, db, groq_replies, heartbeat_age):
    if heartbeat_age:
        add_worker(db, heartbeat_age)
    groq_replies.append(MODEL_FOUND)
    found = await services(api)
    assert not found["worker"]["ok"]
    assert found["database"]["ok"] and found["ai"]["ok"]


async def test_reports_a_wrong_model_and_asks_groq_only_once(api, db, groq_replies):
    groq_replies.append(models("other/model"))
    for _ in range(2):  # a second question to Groq would fail: only one reply is queued
        assert 'no model named "test/model"' in (await services(api))["ai"]["message"]


async def test_reports_a_wrong_critic(api, db, groq_replies):
    groq_replies.append(models("test/model"))
    message = (await services(api))["ai"]["message"]
    assert 'no model named "test/critic"' in message and "CRITIC_MODEL" in message


async def test_database_down(api, monkeypatch, groq_replies):
    groq_replies.append(MODEL_FOUND)

    def refuse(*_, **__):
        raise psycopg.OperationalError("password=secret")

    monkeypatch.setattr("psycopg_pool.AsyncConnectionPool.connection", refuse)
    assert not (await services(api))["database"]["ok"]

    reply = await api.get("/api/filings")
    assert reply.status_code == 503
    assert "secret" not in reply.text


async def test_filings_are_listed_newest_first(api, db):
    assert (await api.get("/api/filings")).json() == []
    add_filing(db, "a", filename="old.pdf")
    add_filing(db, "b", filename="new.pdf", company_name="Infosys")
    listed = (await api.get("/api/filings")).json()
    assert [f["filename"] for f in listed] == ["new.pdf", "old.pdf"]
    assert listed[0]["company_name"] == "Infosys" and listed[0]["status"] == "QUEUED"


@pytest.mark.parametrize(
    "bad",
    [
        {"status": "DONE"},
        {"event_type": "SPLIT"},
        {"sha256": "xyz"},
        {"status": "FAILED"},  # no reason given
        {"failure_reason": "but it didn't fail"},
        {"page_count": 0},
    ],
)
def test_database_rejects_impossible_filings(db, bad):
    with pytest.raises(psycopg.errors.CheckViolation):
        add_filing(db, "c", **bad)


def test_same_file_cannot_be_stored_twice(db):
    add_filing(db, "d")
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_filing(db, "d")


def test_updating_a_filing_moves_updated_at(db):
    add_filing(db, "e")
    db.execute("UPDATE filings SET status = 'PARSING'")
    assert db.execute("SELECT updated_at > created_at FROM filings").fetchone() == (True,)


async def test_buyback_calculator(api):
    reply = await api.post("/api/calculator/buyback", json=INFOSYS)
    assert reply.status_code == 200
    body = reply.json()
    assert body["tender"]["total_tax"] == "10108.80"  # text, so no digit is lost on the way
    assert body["annualised_percent"] is None


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"market_price": "abc"}, "market_price", "valid decimal"),
        ({"offer_price": 1800.5}, "offer_price", "Send decimals as text"),
        ({"offer_price": "NaN"}, "offer_price", "finite"),
        ({"offer_price": "0"}, "offer_price", "greater than 0"),
        ({"shares_held": "0"}, "shares_held", "greater than or equal to 1"),
        ({"small_buys": 12}, "small_per", "more shares than are held"),
        ({"open_date": "2025-11-13"}, "open_date", "before the record date"),
        ({"close_date": "2025-11-19"}, "close_date", "before the opening date"),
        ({"payment_date": "2025-11-25"}, "payment_date", "before the closing date"),
        ({"purchase_date": "2025-11-14"}, "purchase_date", "before the record date"),
        ({"record_date": None, "purchase_date": "2025-12-04"}, "purchase_date", "after the pay"),
    ],
)
async def test_buyback_calculator_names_the_wrong_field(api, changes, field, message):
    reply = await api.post("/api/calculator/buyback", json=INFOSYS | changes)
    assert reply.status_code == 422
    (problem,) = reply.json()["detail"]
    assert problem["loc"] == ["body", field]
    assert message in problem["msg"]


async def test_buyback_calculator_names_every_missing_field(api):
    reply = await api.post("/api/calculator/buyback", json={})
    required = [name for name, field in BuybackInput.model_fields.items() if field.is_required()]
    assert [problem["loc"][1] for problem in reply.json()["detail"]] == required


async def test_buyback_calculator_refuses_offers_under_older_rules(api):
    old = INFOSYS | dict.fromkeys(ONLY_CHECKS) | {"purchase_date": "2020-01-01"}
    for day, code in [("2023-03-08", 422), ("2023-03-09", 200)]:
        reply = await api.post("/api/calculator/buyback", json=old | {"payment_date": day})
        assert reply.status_code == code
