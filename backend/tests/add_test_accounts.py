"""One account per role for the browser tests. Only docker-compose.browser-test.yml runs this."""

import psycopg

from caace.auth import ROLES, hash_password
from caace.config import get_settings

PASSWORD = "only-for-browser-tests"

if __name__ == "__main__":
    with psycopg.connect(get_settings().database_url) as connection:
        for role in ROLES:
            connection.execute(
                """INSERT INTO users (username, name, password_hash, role)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                [role.lower(), f"Test {role.title()}", hash_password(PASSWORD), role],
            )
