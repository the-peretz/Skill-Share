"""Separate local suspension from directory state and record the policy snapshot."""
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute("""
        ALTER TABLE installation ADD access_policy text NOT NULL DEFAULT '{}',
            ADD access_revision bigint NOT NULL DEFAULT 0
    """)
    op.execute("""
        ALTER TABLE users ADD managed_by text NOT NULL DEFAULT 'local'
            CHECK (managed_by IN ('local','combined','oidc','scim')),
            ADD suspended boolean NOT NULL DEFAULT false,
            ADD granted boolean NOT NULL DEFAULT true,
            ADD matched text[] NOT NULL DEFAULT '{}',
            ADD synced_at timestamptz
    """)
    op.execute("UPDATE users SET suspended=true WHERE NOT active AND NOT EXISTS "
               "(SELECT 1 FROM scim_users WHERE user_id=users.id)")
    op.execute("""CREATE TABLE verified_bindings (issuer text,client_id text,claim text,
                   PRIMARY KEY (issuer,client_id,claim))""")
    op.execute("ALTER TABLE devices ADD session_deadline timestamptz")
    op.execute("""ALTER TABLE oidc_flows ADD revision bigint NOT NULL DEFAULT 0,
               ADD sequence bigint GENERATED ALWAYS AS IDENTITY""")
    op.execute("""CREATE TABLE oidc_watermarks (
        issuer text, subject text, issued bigint NOT NULL, sequence bigint NOT NULL,
        PRIMARY KEY (issuer, subject))""")
    op.execute("ALTER TABLE audit_events ADD skill text, ADD version text, ADD client text")
    op.execute("CREATE INDEX audit_skill_idx ON audit_events(skill, id DESC)")


def downgrade():
    op.drop_table("verified_bindings")
    op.execute("ALTER TABLE audit_events DROP skill, DROP version, DROP client")
    op.drop_table("oidc_watermarks")
    op.execute("ALTER TABLE oidc_flows DROP revision, DROP sequence")
    op.execute("ALTER TABLE devices DROP session_deadline")
    op.execute("ALTER TABLE users DROP managed_by, DROP suspended, DROP granted, DROP matched, DROP synced_at")
    op.execute("ALTER TABLE installation DROP access_policy, DROP access_revision")
