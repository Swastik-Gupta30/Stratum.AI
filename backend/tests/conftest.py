import os
import subprocess
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import psycopg
import pytest

from caace import ai, status
from caace.config import get_settings

BACKEND = Path(__file__).parents[1]


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[str]:
    """A brand-new database with every migration applied, dropped afterwards."""
    server = os.environ["DATABASE_URL"]
    name = f"caace_test_{uuid.uuid4().hex[:8]}"
    os.environ["DATABASE_URL"] = f"{server.rsplit('/', 1)[0]}/{name}"
    os.environ["GROQ_API_KEY"] = "test-key"  # so tests can never spend real quota
    os.environ["LLM_MODEL"] = "test/model"
    get_settings.cache_clear()
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            # The same command as in docker-compose.yml
            subprocess.run(["alembic", "upgrade", "head"], cwd=BACKEND, check=True)
            yield os.environ["DATABASE_URL"]
        finally:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture
def db(database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database, autocommit=True) as connection:
        yield connection
        connection.execute("TRUNCATE filings")
        connection.execute("DELETE FROM procrastinate_workers")


@pytest.fixture
def groq_replies(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[httpx.Response | Exception]]:
    """Fake Groq at the network level. Fill the list with replies, in order."""
    replies: list[httpx.Response | Exception] = []

    def send(_: httpx.Request) -> httpx.Response:
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = ai.groq.AsyncGroq(
        api_key="test-key",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(send)),
    )
    monkeypatch.setattr(ai, "_client", lambda: client)
    monkeypatch.setattr(status, "_ai_result", None)
    yield replies


@pytest.fixture
async def api() -> AsyncIterator[httpx.AsyncClient]:
    from caace.api import app

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client,
    ):
        yield client
