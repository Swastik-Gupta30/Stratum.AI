"""workflow: where LangGraph saves how far each filing has come

The tables of langgraph-checkpoint-postgres 3.3. When an upgrade of it adds a step to its
MIGRATIONS list, add a new migration here with the same step. A test compares the two.
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE checkpoint_migrations (v integer PRIMARY KEY);
        INSERT INTO checkpoint_migrations SELECT generate_series(0, 9);

        CREATE TABLE checkpoints (
            thread_id            text NOT NULL,  -- the id of the filing
            checkpoint_ns        text NOT NULL DEFAULT '',
            checkpoint_id        text NOT NULL,
            parent_checkpoint_id text,
            type                 text,
            checkpoint           jsonb NOT NULL,
            metadata             jsonb NOT NULL DEFAULT '{}',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        );
        CREATE INDEX checkpoints_thread_id_idx ON checkpoints (thread_id);

        CREATE TABLE checkpoint_blobs (
            thread_id     text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            channel       text NOT NULL,
            version       text NOT NULL,
            type          text NOT NULL,
            blob          bytea,
            PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
        );
        CREATE INDEX checkpoint_blobs_thread_id_idx ON checkpoint_blobs (thread_id);

        CREATE TABLE checkpoint_writes (
            thread_id     text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            checkpoint_id text NOT NULL,
            task_id       text NOT NULL,
            idx           integer NOT NULL,
            channel       text NOT NULL,
            type          text,
            blob          bytea NOT NULL,
            task_path     text NOT NULL DEFAULT '',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        );
        CREATE INDEX checkpoint_writes_thread_id_idx ON checkpoint_writes (thread_id);

        -- Reading a filing and writing its report are now steps of one workflow, and one job.
        UPDATE procrastinate_jobs SET task_name = 'run_workflow'
        WHERE task_name IN ('read_filing', 'write_report') AND status IN ('todo', 'doing');
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE checkpoint_writes, checkpoint_blobs, checkpoints, checkpoint_migrations;
    """)
