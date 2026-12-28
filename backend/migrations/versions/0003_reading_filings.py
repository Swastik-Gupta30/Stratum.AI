"""reading filings: the PDF, its pages, searchable passages, extracted terms and saved AI replies"""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE EXTENSION IF NOT EXISTS vector;

        -- No filing can exist yet: this migration ships with the first version that has uploads.
        ALTER TABLE filings ADD COLUMN page_count int NOT NULL CHECK (page_count > 0);

        CREATE TABLE filing_files (
            filing_id uuid PRIMARY KEY REFERENCES filings ON DELETE CASCADE,
            content   bytea NOT NULL
        );

        -- words: [[start, end, left, top, right, bottom], ...]. start and end are positions in
        -- `text`; the rest are fractions of the page, so they fit a page drawn at any size.
        CREATE TABLE pages (
            filing_id uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            number    int NOT NULL,
            text      text NOT NULL,
            words     jsonb NOT NULL,
            PRIMARY KEY (filing_id, number)
        );

        CREATE TABLE passages (
            id        bigint PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
            filing_id uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            page      int NOT NULL,
            text      text NOT NULL,
            words     tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
            meaning   vector(384) NOT NULL
        );
        CREATE INDEX passages_filing ON passages (filing_id);

        CREATE TABLE terms (
            filing_id   uuid NOT NULL REFERENCES filings ON DELETE CASCADE,
            name        text NOT NULL,
            status      text NOT NULL CHECK (status IN ('VERIFIED', 'NEEDS_CHECK', 'NOT_FOUND')),
            value       text,   -- in a fixed format, such as 1800 or 2025-11-14
            written     text,   -- as it is in the filing, or as the AI gave it if not there
            quote       text,
            page        int,
            quote_boxes jsonb NOT NULL DEFAULT '[]',
            value_boxes jsonb NOT NULL DEFAULT '[]',
            note        text,   -- why it needs a check
            PRIMARY KEY (filing_id, name),
            CONSTRAINT verified_has_proof CHECK (status <> 'VERIFIED' OR (
                value IS NOT NULL AND quote IS NOT NULL AND page IS NOT NULL
                AND value_boxes <> '[]')),
            CONSTRAINT needs_check_has_reason CHECK ((status = 'NEEDS_CHECK') = (note IS NOT NULL))
        );

        CREATE TABLE ai_replies (
            key               text PRIMARY KEY,   -- hash of the model, messages and answer format
            model             text NOT NULL,
            reply             text NOT NULL,
            prompt_tokens     int NOT NULL,
            completion_tokens int NOT NULL,
            created_at        timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE ai_replies, terms, passages, pages, filing_files;
        ALTER TABLE filings DROP COLUMN page_count;
    """)
