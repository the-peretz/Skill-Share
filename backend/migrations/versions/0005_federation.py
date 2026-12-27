"""Optional identity provider mappings and browser login transactions."""
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("""
        CREATE TABLE oidc_links (
            issuer text NOT NULL,
            subject text NOT NULL,
            user_id uuid NOT NULL REFERENCES users,
            PRIMARY KEY (issuer, subject),
            UNIQUE (issuer, user_id)
        )
    """)
    op.execute("""
        CREATE TABLE oidc_flows (
            state_hash bytea PRIMARY KEY,
            proof_hash bytea NOT NULL,
            issuer text NOT NULL,
            nonce text NOT NULL,
            verifier text NOT NULL,
            expires timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE scim_users (
            user_id uuid PRIMARY KEY REFERENCES users,
            external_id text UNIQUE
        )
    """)


def downgrade():
    for table in ("scim_users", "oidc_flows", "oidc_links"):
        op.drop_table(table)
