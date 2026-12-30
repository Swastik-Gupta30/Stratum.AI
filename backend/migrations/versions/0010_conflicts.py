"""terms: where the filing itself gives another value"""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute("ALTER TABLE terms ADD COLUMN conflict jsonb;")


def downgrade() -> None:
    op.execute("ALTER TABLE terms DROP COLUMN conflict;")
