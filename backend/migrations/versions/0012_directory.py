"""SCIM profile attributes, directory groups and reserved identifiers."""
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute("""
        ALTER TABLE scim_users ADD directory_active boolean NOT NULL DEFAULT true,
            ADD profile jsonb NOT NULL DEFAULT '{}'
    """)
    op.execute("UPDATE scim_users SET directory_active=u.active FROM users u WHERE user_id=u.id")
    op.execute("""
        CREATE TABLE scim_groups (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            display_name text NOT NULL UNIQUE,
            external_id text UNIQUE
        )
    """)
    op.execute("""
        CREATE TABLE scim_members (
            group_id uuid REFERENCES scim_groups ON DELETE CASCADE,
            user_id uuid REFERENCES scim_users ON DELETE CASCADE,
            PRIMARY KEY (group_id,user_id)
        )
    """)
    op.execute("CREATE INDEX scim_members_user_idx ON scim_members(user_id)")
    op.execute("""
        CREATE TABLE retired_subjects (
            issuer text NOT NULL, subject text NOT NULL, previous_user uuid REFERENCES users, PRIMARY KEY (issuer,subject)
        )
    """)
    op.execute("CREATE TABLE retired_external_ids (external_id text PRIMARY KEY)")
    op.execute("""
        CREATE TABLE scim_status (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            token_digest bytea, last_users_get timestamptz, last_group_sync timestamptz,
            last_change timestamptz, last_error text, last_error_at timestamptz
        )
    """)
    op.execute("INSERT INTO scim_status DEFAULT VALUES")


def downgrade():
    for table in ("scim_status", "retired_external_ids", "retired_subjects", "scim_members", "scim_groups"):
        op.drop_table(table)
    op.execute("ALTER TABLE scim_users DROP directory_active, DROP profile")
