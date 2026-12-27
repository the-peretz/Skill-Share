"""Tie MCP grants to the portal session that approved them."""
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    op.execute("""
        CREATE TABLE oauth_codes (
            digest bytea PRIMARY KEY,
            portal bytea NOT NULL REFERENCES sessions(digest) ON DELETE CASCADE,
            registration bytea NOT NULL,
            challenge text NOT NULL,
            scopes text[] NOT NULL,
            expires timestamptz NOT NULL DEFAULT now() + interval '90 seconds'
        )
    """)
    op.execute("CREATE INDEX oauth_codes_portal ON oauth_codes(portal)")
    op.execute("""
        ALTER TABLE sessions ADD oauth_registration bytea,
            ADD oauth_portal bytea REFERENCES sessions(digest) ON DELETE CASCADE
    """)
    op.execute("CREATE INDEX oauth_sessions ON sessions(oauth_portal) WHERE oauth_portal IS NOT NULL")


def downgrade():
    # Never downgrade an OAuth credential into an ordinary device token.
    op.execute("DELETE FROM sessions WHERE oauth_registration IS NOT NULL")
    op.execute("ALTER TABLE sessions DROP oauth_registration, DROP oauth_portal")
    op.drop_table("oauth_codes")
