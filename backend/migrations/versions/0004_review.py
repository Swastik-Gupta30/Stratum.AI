"""review: accounts, corrections, notes, history and reports"""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id            bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            username      text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9._-]{2,40}$'),
            name          text NOT NULL CHECK (name <> ''),
            password_hash text NOT NULL,
            role          text NOT NULL CHECK (role IN ('VIEWER', 'ANALYST', 'APPROVER')),
            active        boolean NOT NULL DEFAULT true,  -- never deleted: the history names them
            created_at    timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE sessions (
            token_hash bytea PRIMARY KEY,  -- a stolen copy of this table can't be used to sign in
            user_id    bigint NOT NULL REFERENCES users ON DELETE CASCADE,
            expires_at timestamptz NOT NULL
        );

        -- version goes up with every change a person makes, so that nobody overwrites or approves
        -- something they haven't seen.
        ALTER TABLE filings
            ADD COLUMN version int NOT NULL DEFAULT 1,
            ADD COLUMN notes text NOT NULL DEFAULT '';

        -- Everything that happened to a filing. A corrected value lives here and nowhere else:
        -- `terms` keeps what was read from the PDF, and the newest correction of a term wins.
        CREATE TABLE history (
            id        bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            filing_id uuid NOT NULL REFERENCES filings,
            at        timestamptz NOT NULL DEFAULT now(),
            user_id   bigint REFERENCES users,  -- null when CAACE did it by itself
            action    text NOT NULL CHECK (action IN (
                'UPLOADED', 'READ', 'FAILED', 'RETRIED', 'CORRECTED', 'NOTED', 'APPROVED',
                'REJECTED', 'REPORTED')),
            term      text,
            old_value text,
            new_value text,
            reason    text,
            CONSTRAINT person_is_named CHECK (
                (user_id IS NULL) = (action IN ('READ', 'FAILED', 'REPORTED'))),
            CONSTRAINT correction_names_term CHECK ((action = 'CORRECTED') = (term IS NOT NULL)),
            CONSTRAINT decision_has_reason CHECK (
                action NOT IN ('CORRECTED', 'REJECTED', 'FAILED') OR reason <> ''
                AND reason IS NOT NULL)
        );
        CREATE INDEX history_filing ON history (filing_id, id);

        CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'The history can only be added to.';
        END $$;
        CREATE TRIGGER history_is_permanent BEFORE UPDATE OR DELETE ON history
            FOR EACH ROW EXECUTE FUNCTION refuse_change();

        -- content is fixed at the moment of approval. Only the summary is added afterwards.
        CREATE TABLE reports (
            filing_id    uuid PRIMARY KEY REFERENCES filings,  -- so a filing has one report
            content      jsonb NOT NULL,
            summary      text,
            summary_note text  -- why the summary isn't the AI's
        );
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE reports, history, sessions, users;
        DROP FUNCTION refuse_change();
        ALTER TABLE filings DROP COLUMN version, DROP COLUMN notes;
    """)
