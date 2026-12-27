"""A distribution policy is independent from each user's personal installs."""
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    op.execute("""
        CREATE TABLE department_assignments (
            slug text PRIMARY KEY REFERENCES skills ON DELETE CASCADE,
            assigned_by uuid NOT NULL REFERENCES users,
            assigned_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    op.drop_table("department_assignments")
