"""agents: what each agent did, and what CAACE learned from people's corrections"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        -- One line per thing an agent did, in words for the user. A step that is repeated after a
        -- crash writes the same line again, so the line's place is its key.
        CREATE TABLE agent_steps (
            filing_id uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            round     int NOT NULL,   -- 0: the first reading, 1: the second look
            agent     text NOT NULL,
            number    int NOT NULL,
            text      text NOT NULL,
            at        timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (filing_id, round, agent, number)
        );

        -- Where to look and what went wrong, from the corrections of approved filings. Never the
        -- old value: numbers, months and names are taken out before anything is saved here.
        CREATE TABLE lessons (
            id         bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            filing_id  uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            event_type text NOT NULL,
            term       text NOT NULL,
            problem    text NOT NULL,
            reason     text NOT NULL,
            wording    text,          -- how the filing put it, if the value was found there
            meaning    vector(384) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (filing_id, term)
        );

        -- The workflow's steps have new names. Filings that are being read start over, which
        -- repeats no finished work. Those that wait for a person stay where they are.
        DELETE FROM checkpoint_writes WHERE thread_id IN
            (SELECT id::text FROM filings WHERE status <> 'IN_REVIEW');
        DELETE FROM checkpoint_blobs WHERE thread_id IN
            (SELECT id::text FROM filings WHERE status <> 'IN_REVIEW');
        DELETE FROM checkpoints WHERE thread_id IN
            (SELECT id::text FROM filings WHERE status <> 'IN_REVIEW');
    """)


def downgrade() -> None:
    op.execute("DROP TABLE lessons, agent_steps;")
