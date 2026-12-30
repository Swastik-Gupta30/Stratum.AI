"""small-to-big search: each passage is found by the meaning of its small pieces"""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE pieces (
            passage_id bigint NOT NULL REFERENCES passages ON DELETE CASCADE,
            meaning    vector(384) NOT NULL
        );
        CREATE INDEX pieces_passage ON pieces (passage_id);

        -- The passages of older filings stay one big piece, so they can be searched as before.
        INSERT INTO pieces SELECT id, meaning FROM passages;
        ALTER TABLE passages DROP COLUMN meaning;
    """)


def downgrade() -> None:
    op.execute("""
        -- The meaning of a whole passage would have to be worked out again from its text, so its
        -- first piece stands in for it.
        ALTER TABLE passages ADD COLUMN meaning vector(384);
        UPDATE passages SET meaning = (
            SELECT pieces.meaning FROM pieces WHERE passage_id = passages.id LIMIT 1);
        ALTER TABLE passages ALTER COLUMN meaning SET NOT NULL;
        DROP TABLE pieces;
    """)
