"""Keep public changelogs separate from private review feedback."""
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("""
        ALTER TABLE skill_versions
            ADD COLUMN changelog varchar(4096),
            ADD COLUMN feedback varchar(4096)
    """)


def downgrade():
    op.drop_column("skill_versions", "feedback")
    op.drop_column("skill_versions", "changelog")
