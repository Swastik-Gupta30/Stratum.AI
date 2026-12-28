"""Manage accounts from the command line. There is no sign-up page.

docker compose exec api python -m caace.users add priya "Priya Shah" APPROVER
docker compose exec api python -m caace.users password priya
docker compose exec api python -m caace.users role priya VIEWER
docker compose exec api python -m caace.users disable priya    (or enable)
"""

import argparse
import getpass
import sys

import psycopg

from caace.auth import MIN_PASSWORD, ROLES, hash_password
from caace.config import get_settings


def _ask_password() -> str:
    if sys.stdin.isatty():
        password = getpass.getpass(f"Password (at least {MIN_PASSWORD} characters): ")
        if password != getpass.getpass("The same password again: "):
            sys.exit("The two passwords differ. Nothing was changed.")
    else:
        password = sys.stdin.readline().rstrip("\r\n")
    if len(password) < MIN_PASSWORD:
        sys.exit(f"The password needs at least {MIN_PASSWORD} characters. Nothing was changed.")
    return password


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m caace.users", description="Manage accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("add", "password", "role", "disable", "enable"):
        sub = commands.add_parser(command)
        sub.add_argument("username", type=str.lower)
        if command == "add":
            sub.add_argument("name", help="shown in the history and on reports")
        if command in ("add", "role"):
            sub.add_argument("role", type=str.upper, choices=ROLES)
    given = parser.parse_args(arguments)

    with psycopg.connect(get_settings().database_url) as connection:
        if given.command == "add":
            try:
                connection.execute(
                    "INSERT INTO users (username, name, password_hash, role)"
                    " VALUES (%s, %s, %s, %s)",
                    [
                        given.username,
                        given.name.strip(),
                        hash_password(_ask_password()),
                        given.role,
                    ],
                )
            except psycopg.errors.UniqueViolation:
                sys.exit(f'There is already an account named "{given.username}".')
            except psycopg.errors.CheckViolation:
                sys.exit(
                    "A username has 2 to 40 letters, digits, dots, dashes or underscores, and "
                    "the name can't be empty."
                )
            print(f"Added {given.username} ({given.role}).")
            return

        new: str | bool
        if given.command == "password":
            column, new = "password_hash", hash_password(_ask_password())
        elif given.command == "role":
            column, new = "role", given.role
        else:
            column, new = "active", given.command == "enable"
        found = connection.execute(
            f"UPDATE users SET {column} = %s WHERE username = %s RETURNING id",  # noqa: S608
            [new, given.username],
        ).fetchone()
        if not found:
            sys.exit(f'There is no account named "{given.username}".')
        # Whoever is signed in with this account has to sign in again.
        connection.execute("DELETE FROM sessions WHERE user_id = %s", found)
        print(f"Updated {given.username}.")


if __name__ == "__main__":
    main()
