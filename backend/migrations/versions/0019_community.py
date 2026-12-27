"""Review public sources by content digest."""
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    op.execute("""
        CREATE TABLE community_sources (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_id uuid NOT NULL REFERENCES users,
            repo text NOT NULL, path text NOT NULL, digest text NOT NULL,
            state text NOT NULL DEFAULT 'pending'
                CHECK (state IN ('pending','approved','rejected','withdrawn')),
            submitted_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("ALTER TABLE skill_versions ADD COLUMN source_id uuid REFERENCES community_sources")
    op.execute("""CREATE UNIQUE INDEX active_sources ON community_sources(lower(repo),path,digest)
        WHERE state IN ('pending','approved')""")


def downgrade():
    op.drop_column("skill_versions","source_id")
    op.drop_table("community_sources")
