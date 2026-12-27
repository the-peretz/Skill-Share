"""Optional MCP permissions belong to a single device grant and session."""
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    for table in ("devices", "sessions"):
        op.execute(f"""
            ALTER TABLE {table} ADD COLUMN mcp_scopes text[] NOT NULL DEFAULT '{{}}'
                CHECK (mcp_scopes <@ ARRAY['author','reviewer']
                       AND (audience='mcp' OR cardinality(mcp_scopes)=0))
        """)


def downgrade():
    for table in ("devices", "sessions"):
        op.drop_column(table, "mcp_scopes")
