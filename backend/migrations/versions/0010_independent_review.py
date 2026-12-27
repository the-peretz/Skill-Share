"""Recover submitters, leaving pre-policy approvals without independent evidence."""
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("""
        ALTER TABLE skill_versions
            ADD COLUMN submitted_by uuid REFERENCES users,
            ADD COLUMN approved_by uuid REFERENCES users
    """)
    op.execute("""
        UPDATE skill_versions v SET submitted_by = submissions.actor
        FROM (
            SELECT detail, (array_agg(user_id))[1] AS actor FROM audit_events
            WHERE action='skill.submit' GROUP BY detail HAVING count(*)=1
        ) submissions
        WHERE v.id::text=submissions.detail AND v.status='pending'
    """)


def downgrade():
    op.drop_column("skill_versions", "approved_by")
    op.drop_column("skill_versions", "submitted_by")
