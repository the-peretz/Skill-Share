"""Bind manager privileges to existing memberships."""
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.execute("ALTER TABLE user_teams ADD COLUMN is_manager boolean NOT NULL DEFAULT false")
    op.execute("""
        ALTER TABLE users ADD COLUMN managed_department_id uuid
            CHECK (managed_department_id IS NULL OR managed_department_id IS NOT DISTINCT FROM department_id)
    """)


def downgrade():
    op.drop_column("users", "managed_department_id")
    op.drop_column("user_teams", "is_manager")
