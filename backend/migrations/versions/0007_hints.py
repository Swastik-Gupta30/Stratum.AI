"""hints: a person can send an agent to search again, and the site shows who is working"""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE filings
            ADD COLUMN working text,  -- the agent that is busy with this filing right now
            DROP CONSTRAINT filings_status_check,
            ADD CONSTRAINT filings_status_check CHECK (status IN (
                'QUEUED', 'PARSING', 'EXTRACTING', 'CHECKING', 'IN_REVIEW', 'SEARCHING',
                'FINALISING', 'COMPLETED', 'REJECTED', 'FAILED'));

        -- Why a term with a good quote still needs a check has to be known on its own: when an
        -- agent finds a better value for one term, others may be fine again.
        ALTER TABLE terms
            ADD COLUMN proven boolean NOT NULL DEFAULT false,  -- the quote proves the value
            ADD COLUMN doubt text;                             -- what the critic holds against it
        UPDATE terms SET
            proven = status = 'VERIFIED' OR note LIKE 'The critic doubts this: %'
                OR note LIKE 'Price times shares isn''t %' OR note LIKE '%, so one may be wrong.',
            doubt = substring(note FROM '^The critic doubts this: (.*)$');
        ALTER TABLE terms ADD CONSTRAINT verified_is_proven
            CHECK (status <> 'VERIFIED' OR (proven AND doubt IS NULL));

        -- SEARCHED: a person sent an agent, with the hint as the reason. SEARCH_ENDED: the result.
        ALTER TABLE history
            DROP CONSTRAINT history_action_check,
            DROP CONSTRAINT person_is_named,
            DROP CONSTRAINT correction_names_term,
            DROP CONSTRAINT decision_has_reason,
            ADD CONSTRAINT history_action_check CHECK (action IN (
                'UPLOADED', 'READ', 'FAILED', 'RETRIED', 'CORRECTED', 'NOTED', 'APPROVED',
                'REJECTED', 'REPORTED', 'SEARCHED', 'SEARCH_ENDED')),
            ADD CONSTRAINT person_is_named CHECK (
                (user_id IS NULL) = (action IN ('READ', 'FAILED', 'REPORTED', 'SEARCH_ENDED'))),
            ADD CONSTRAINT event_names_term CHECK (
                (action IN ('CORRECTED', 'SEARCHED', 'SEARCH_ENDED')) = (term IS NOT NULL)),
            ADD CONSTRAINT event_has_reason CHECK (
                action NOT IN ('CORRECTED', 'REJECTED', 'FAILED', 'SEARCHED', 'SEARCH_ENDED')
                OR reason <> '' AND reason IS NOT NULL);
    """)


def downgrade() -> None:
    raise NotImplementedError("The history can hold searches now, and it can't be changed.")
