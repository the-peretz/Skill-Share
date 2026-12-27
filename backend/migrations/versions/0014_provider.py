"""Encrypted provider settings and short-lived, administrator-bound test flows."""
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute("ALTER TABLE installation ADD provider_ciphertext bytea, ADD provider_fingerprint bytea")
    op.execute("""
        CREATE TABLE provider_tests (
            state_hash bytea PRIMARY KEY, proof_hash bytea NOT NULL, session_hash bytea NOT NULL,
            revision bigint NOT NULL, candidate bytea NOT NULL, nonce text NOT NULL, verifier text NOT NULL,
            expires timestamptz NOT NULL DEFAULT now()+interval '5 minutes',
            tested boolean NOT NULL DEFAULT false
        )
    """)


def downgrade():
    op.drop_table("provider_tests")
    op.execute("ALTER TABLE installation DROP provider_ciphertext, DROP provider_fingerprint")
