"""Personal subscriptions to released skills."""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""
        CREATE TABLE installs (
            user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            slug text NOT NULL REFERENCES skills ON DELETE CASCADE,
            PRIMARY KEY (user_id, slug)
        )
    """)
    op.execute("CREATE INDEX installs_by_slug ON installs(slug)")


def downgrade():
    op.drop_table("installs")
