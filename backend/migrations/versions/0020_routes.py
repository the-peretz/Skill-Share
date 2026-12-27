"""Scoped notifications and per-skill GitHub destinations."""
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade():
    op.execute("""CREATE TABLE department_hooks (
        department_id uuid PRIMARY KEY REFERENCES departments ON DELETE CASCADE,
        ciphertext bytea NOT NULL, destination bytea NOT NULL
    )""")
    op.execute("""CREATE TABLE plugin_targets (
        slug text PRIMARY KEY REFERENCES skills ON DELETE CASCADE,
        repo text NOT NULL, prefix text NOT NULL
    )""")
    op.execute("""ALTER TABLE release_deliveries
        DROP CONSTRAINT release_deliveries_version_id_channel_key,
        DROP CONSTRAINT release_deliveries_channel_check,
        ADD CHECK(channel IN ('slack','github','department')),
        ADD UNIQUE(version_id, channel, destination)""")


def downgrade():
    # Preserve history by refusing downgrade when new routes have been used.
    op.execute("""ALTER TABLE release_deliveries
        DROP CONSTRAINT release_deliveries_version_id_channel_destination_key,
        DROP CONSTRAINT release_deliveries_channel_check,
        ADD CHECK(channel IN ('slack','github')),
        ADD UNIQUE(version_id, channel)""")
    op.drop_table("plugin_targets")
    op.drop_table("department_hooks")
