"""audits: what the auditor found about a SEBI check that isn't a pass"""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE audits (
            id          bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            filing_id   uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            rule        text NOT NULL,
            facts       jsonb NOT NULL,               -- the values that the check used then
            steps       jsonb NOT NULL DEFAULT '[]',  -- what the agent did, in words for the user
            points      jsonb,                        -- the statements that were proven
            left_out    int NOT NULL DEFAULT 0,       -- how many weren't
            error       text,
            ended_at    timestamptz,
            UNIQUE (filing_id, rule),
            CONSTRAINT ended_with_one_result CHECK (
                num_nonnulls(points, error) = (ended_at IS NOT NULL)::int)
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE audits;")
