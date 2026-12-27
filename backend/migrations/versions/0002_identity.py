"""Local accounts, installation credentials and revocable sessions."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("""
        ALTER TABLE installation ADD initialized boolean NOT NULL DEFAULT false,
            ADD setup_digest bytea, ADD setup_expires timestamptz
    """)
    for table in ("teams", "departments"):
        op.execute(f"""
            CREATE TABLE {table} (
                id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                name text NOT NULL UNIQUE
            )
        """)
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text NOT NULL UNIQUE,
            name text NOT NULL,
            password_hash text NOT NULL,
            is_admin boolean NOT NULL DEFAULT false,
            active boolean NOT NULL DEFAULT true,
            department_id uuid REFERENCES departments
        )
    """)
    op.execute("""
        CREATE TABLE user_teams (
            user_id uuid REFERENCES users,
            team_id uuid REFERENCES teams,
            PRIMARY KEY (user_id, team_id)
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            digest bytea PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES users,
            audience text NOT NULL CHECK (audience IN ('portal','cli','mcp')),
            expires timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE devices (
            digest bytea PRIMARY KEY,
            code_digest bytea UNIQUE NOT NULL,
            audience text NOT NULL CHECK (audience IN ('cli','mcp')),
            user_id uuid REFERENCES users,
            expires timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE rate_limits (
            bucket bytea PRIMARY KEY,
            attempts integer NOT NULL,
            expires timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE audit_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id uuid REFERENCES users,
            action text NOT NULL,
            detail text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    for table in ("audit_events", "rate_limits", "devices", "sessions", "user_teams",
                  "users", "teams", "departments"):
        op.drop_table(table)
    op.execute("""
        ALTER TABLE installation DROP initialized, DROP setup_digest, DROP setup_expires
    """)
