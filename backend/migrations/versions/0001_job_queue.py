"""job queue

Installs the tables of Procrastinate 3.12. When upgrading Procrastinate, add a new
migration with the SQL files its release notes point to.
"""

from pathlib import Path

import procrastinate
from alembic import op

revision = "0001"
down_revision = None

SCHEMA = Path(procrastinate.__file__).parent / "sql" / "schema.sql"


def upgrade() -> None:
    # Straight to the driver: the file has many statements, plus % and : characters
    # that SQLAlchemy would try to interpret.
    driver = op.get_bind().connection.driver_connection
    driver.execute(SCHEMA.read_text(encoding="utf-8"))


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead of removing the job queue.")
