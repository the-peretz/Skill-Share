"""Durable purge queue and separate, explicit MCP deletion consent."""
from alembic import op
from sqlalchemy import inspect


def permissions(values):
    for table in ("devices", "sessions"):
        checks = inspect(op.get_bind()).get_check_constraints(table)
        old, = [c for c in checks if "mcp_scopes" in c["sqltext"]]
        op.drop_constraint(old["name"], table, type_="check")
        op.create_check_constraint(table+"_scope_check", table,
            f"mcp_scopes <@ ARRAY[{values}] AND (audience='mcp' OR cardinality(mcp_scopes)=0)")


revision = "0021"
down_revision = "0020"


def upgrade():
    permissions("'author','reviewer','delete'")
    op.execute("""CREATE TABLE package_purges (
        version_id uuid PRIMARY KEY, due timestamptz NOT NULL DEFAULT now(),
        attempts integer NOT NULL DEFAULT 0)""")


def downgrade():
    op.execute("DO $$ BEGIN IF EXISTS(SELECT FROM package_purges) THEN RAISE EXCEPTION 'Pending cleanup'; END IF; END $$")
    op.drop_table("package_purges")
    for table in ("devices", "sessions"):
        op.execute(f"DELETE FROM {table} WHERE 'delete'=ANY(mcp_scopes)")
    permissions("'author','reviewer'")
