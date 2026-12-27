"""Store the encrypted model connection with the installation."""
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.execute("ALTER TABLE installation ADD COLUMN gateway_ciphertext bytea")


def downgrade():
    op.drop_column("installation", "gateway_ciphertext")
