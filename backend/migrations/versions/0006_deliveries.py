"""Transactional delivery queue for optional release integrations."""
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("""
        CREATE TABLE release_deliveries (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            version_id uuid NOT NULL REFERENCES skill_versions,
            channel text NOT NULL CHECK (channel IN ('github','slack')),
            destination bytea NOT NULL,
            status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','delivered','failed')),
            due timestamptz NOT NULL DEFAULT now(),
            attempts integer NOT NULL DEFAULT 0,
            lease uuid,
            UNIQUE(version_id, channel)
        )
    """)
    op.execute("CREATE INDEX deliveries_due ON release_deliveries (due) WHERE status='pending'")


def downgrade():
    op.drop_table("release_deliveries")
