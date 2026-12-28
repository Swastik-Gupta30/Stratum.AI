"""Accounts, passwords and sessions, and who may do what."""

import asyncio
import hashlib
import hmac
import secrets
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal, get_args

from fastapi import Depends, HTTPException, Request
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import BaseModel

Role = Literal["VIEWER", "ANALYST", "APPROVER"]  # each may do everything the one before it may
ROLES: tuple[Role, ...] = get_args(Role)

COOKIE = "caace_session"
SESSION_HOURS = 12
MIN_PASSWORD = 10

Connection = AsyncConnection[DictRow]


class User(BaseModel):
    id: int
    username: str
    name: str
    role: Role


def _scrypt(password: str, salt: bytes) -> bytes:
    # One of the settings OWASP recommends. It needs 16 MB, which also fits a small server.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def _matches(password: str, stored: str) -> bool:
    salt, digest = (bytes.fromhex(part) for part in stored.split(":"))
    return hmac.compare_digest(_scrypt(password, salt), digest)


# Checked when the username is unknown, so that the answer takes equally long.
_NOBODY = f"{bytes(16).hex()}:{bytes(64).hex()}"


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def sign_in(connection: Connection, username: str, password: str) -> tuple[User, str] | None:
    """The user and a new session token, or None if the name or the password is wrong."""
    cursor = await connection.execute(
        "SELECT * FROM users WHERE username = %s AND active", [username.strip().lower()]
    )
    row = await cursor.fetchone()
    stored = row["password_hash"] if row else _NOBODY
    if not await asyncio.to_thread(_matches, password, stored) or not row:
        return None
    return User.model_validate(row), await start_session(connection, row["id"])


async def start_session(connection: Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    await connection.execute("DELETE FROM sessions WHERE expires_at < now()")
    await connection.execute(
        "INSERT INTO sessions VALUES (%s, %s, now() + make_interval(hours => %s))",
        [_token_hash(token), user_id, SESSION_HOURS],
    )
    return token


async def sign_out(connection: Connection, token: str) -> None:
    await connection.execute("DELETE FROM sessions WHERE token_hash = %s", [_token_hash(token)])


async def user_of(request: Request) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    async with request.app.state.pool.connection() as connection:
        cursor = await connection.execute(
            """SELECT users.* FROM sessions JOIN users ON users.id = user_id
               WHERE token_hash = %s AND expires_at > now() AND active""",
            [_token_hash(token)],
        )
        row = await cursor.fetchone()
    return User.model_validate(row) if row else None


def _at_least(role: Role) -> Callable[[Request], Awaitable[User]]:
    async def check(request: Request) -> User:
        user = await user_of(request)
        if not user:
            raise HTTPException(401, "Sign in to continue.")
        if ROLES.index(user.role) < ROLES.index(role):
            raise HTTPException(
                403, f"Your account can't do this. It needs the {role.title()} role."
            )
        return user

    return check


# Every route names one of these, or is on the list of public routes in tests/test_auth.py.
Viewer = Annotated[User, Depends(_at_least("VIEWER"))]
Analyst = Annotated[User, Depends(_at_least("ANALYST"))]
Approver = Annotated[User, Depends(_at_least("APPROVER"))]
