"""filings: the same file can be read again as another type of filing"""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE filings DROP CONSTRAINT filings_sha256_key,
            ADD CONSTRAINT one_filing_per_file_and_type UNIQUE (sha256, event_type);
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE filings DROP CONSTRAINT one_filing_per_file_and_type,
            ADD CONSTRAINT filings_sha256_key UNIQUE (sha256);
    """)
