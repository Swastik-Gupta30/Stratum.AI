"""questions: what people ask about a filing, and the answers"""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE questions (
            id          bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            filing_id   uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            user_id     bigint NOT NULL REFERENCES users,
            question    text NOT NULL CHECK (question <> ''),
            steps       jsonb NOT NULL DEFAULT '[]',  -- what the agent did, in words for the user
            points      jsonb,                        -- the statements that were proven
            left_out    int NOT NULL DEFAULT 0,       -- how many weren't
            error       text,
            asked_at    timestamptz NOT NULL DEFAULT now(),
            answered_at timestamptz,
            CONSTRAINT ended_with_one_result CHECK (
                num_nonnulls(points, error) = (answered_at IS NOT NULL)::int)
        );
        -- One open question per filing, so nobody can use up the AI's limit by accident.
        CREATE UNIQUE INDEX one_open_question ON questions (filing_id) WHERE answered_at IS NULL;
        CREATE INDEX questions_of_filing ON questions (filing_id, id);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE questions;")
