import json
import os
import subprocess
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AsyncExitStack
from pathlib import Path

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from caace import ai, auth, status
from caace.config import get_settings
from tests import fake_groq

BACKEND = Path(__file__).parents[1]


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[str]:
    """A brand-new database with every migration applied, dropped afterwards."""
    server = os.environ["DATABASE_URL"]
    name = f"caace_test_{uuid.uuid4().hex[:8]}"
    os.environ["DATABASE_URL"] = f"{server.rsplit('/', 1)[0]}/{name}"
    os.environ["GROQ_API_KEY"] = "test-key"  # so tests can never spend real quota
    os.environ["LLM_MODEL"] = "test/model"
    os.environ["CRITIC_MODEL"] = "test/critic"
    os.environ["COHERE_API_KEY"] = "test-key"
    os.environ["RERANK_MODEL"] = "test/rerank"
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
        connection.execute("TRUNCATE filings, users, ai_replies, procrastinate_jobs CASCADE")
        connection.execute("TRUNCATE checkpoints, checkpoint_blobs, checkpoint_writes")
        connection.execute("DELETE FROM procrastinate_workers")


@pytest.fixture
async def connection(db: psycopg.Connection) -> AsyncIterator[psycopg.AsyncConnection]:
    """What a background job gets. Tables are emptied afterwards."""
    async with await psycopg.AsyncConnection.connect(
        os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row
    ) as connection:
        yield connection


Reply = httpx.Response | Exception | Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def groq_replies(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Reply]]:
    """Fake Groq at the network level. Fill the list with replies, in order."""
    replies: list[Reply] = []

    def send(request: httpx.Request) -> httpx.Response:
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply

    client = ai.groq.AsyncGroq(
        api_key="test-key",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(send)),
    )
    monkeypatch.setattr(ai, "_client", lambda: client)
    monkeypatch.setattr(status, "_ai_result", None)
    yield replies


@pytest.fixture(autouse=True)
def cohere_replies(monkeypatch: pytest.MonkeyPatch) -> list[Reply]:
    """Fake Cohere at the network level. It sorts by shared words, unless the list has replies."""
    replies: list[Reply] = []

    def send(request: httpx.Request) -> httpx.Response:
        if not replies:
            return httpx.Response(200, json=fake_groq.rerank(json.loads(request.content)))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply

    client = httpx.AsyncClient(base_url="http://cohere", transport=httpx.MockTransport(send))
    monkeypatch.setattr(ai, "_cohere", lambda: client)
    return replies


@pytest.fixture
async def visitor(db: psycopg.Connection) -> AsyncIterator[httpx.AsyncClient]:
    """The API, seen by someone who isn't signed in."""
    from caace.api import app

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client,
    ):
        yield client


SignIn = Callable[[str], Awaitable[httpx.AsyncClient]]


@pytest.fixture
async def as_role(
    visitor: httpx.AsyncClient, connection: psycopg.AsyncConnection
) -> AsyncIterator[SignIn]:
    """`await as_role("ANALYST")` is the API, seen by Asha Analyst. Skips the slow password hash."""
    async with AsyncExitStack() as clients:

        async def sign_in(role: str) -> httpx.AsyncClient:
            name = f"Asha {role.title()}"
            cursor = await connection.execute(
                """INSERT INTO users (username, name, password_hash, role)
                   VALUES (%s, %s, '', %s) ON CONFLICT (username) DO UPDATE SET role = excluded.role
                   RETURNING id""",
                [role.lower(), name, role],
            )
            token = await auth.start_session(connection, (await cursor.fetchone())["id"])
            return await clients.enter_async_context(
                httpx.AsyncClient(
                    transport=visitor._transport,
                    base_url="http://test",
                    cookies={auth.COOKIE: token},
                )
            )

        yield sign_in


@pytest.fixture
async def api(as_role: SignIn) -> httpx.AsyncClient:
    """The API, seen by an approver, who may do everything."""
    return await as_role("APPROVER")
