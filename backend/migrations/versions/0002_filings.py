"""filings"""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE filings (
            id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            filename       text NOT NULL,
            sha256         text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            event_type     text NOT NULL CHECK (event_type IN (
                'BUYBACK', 'OPEN_OFFER', 'RIGHTS_ISSUE', 'MERGER', 'DEMERGER')),
            company_name   text,
            status         text NOT NULL DEFAULT 'QUEUED' CHECK (status IN (
                'QUEUED', 'PARSING', 'EXTRACTING', 'CHECKING', 'IN_REVIEW',
                'FINALISING', 'COMPLETED', 'REJECTED', 'FAILED')),
            failure_reason text,
            created_at     timestamptz NOT NULL DEFAULT now(),
            updated_at     timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT failed_has_reason CHECK ((status = 'FAILED') = (failure_reason IS NOT NULL))
        );
        CREATE INDEX filings_newest ON filings (created_at DESC);

        CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END $$;
        CREATE TRIGGER filings_updated_at BEFORE UPDATE ON filings
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE filings; DROP FUNCTION set_updated_at();")
