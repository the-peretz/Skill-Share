"""Private, mutable author workspaces outside the version and job tables."""
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    op.execute("""
        CREATE TABLE drafts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            content jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX drafts_owner ON drafts(owner_id, updated_at DESC)")


def downgrade():
    op.drop_table("drafts")
