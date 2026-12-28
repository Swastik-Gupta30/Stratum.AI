import httpx
import psycopg
import pytest


def models(*names: str) -> httpx.Response:
    data = [{"id": n, "object": "model", "created": 0, "owned_by": "test"} for n in names]
    return httpx.Response(200, json={"object": "list", "data": data})


MODEL_FOUND = models("other/model", "test/model")


def add_worker(db, heartbeat_age: str) -> None:
    db.execute(
        "INSERT INTO procrastinate_workers (last_heartbeat) VALUES (now() - %s::interval)",
        [heartbeat_age],
    )


def add_filing(db, digit: str, **values) -> None:
    row = {"filename": "f.pdf", "sha256": digit * 64, "event_type": "BUYBACK", **values}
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
    assert all(s["ok"] for s in (await services(api)).values())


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
