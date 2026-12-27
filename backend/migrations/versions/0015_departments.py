"""Allow a user to belong to and manage multiple departments."""
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.execute("""
        CREATE TABLE user_departments (
            user_id uuid REFERENCES users,
            department_id uuid REFERENCES departments,
            is_manager boolean NOT NULL DEFAULT false,
            PRIMARY KEY (user_id, department_id)
        )
    """)
    op.execute("""
        INSERT INTO user_departments (user_id, department_id, is_manager)
        SELECT id, department_id, managed_department_id IS NOT NULL
        FROM users WHERE department_id IS NOT NULL
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT user_id FROM user_departments GROUP BY user_id HAVING count(*) > 1) THEN
                RAISE EXCEPTION 'Reduce memberships to one department per user before downgrading';
            END IF;
        END $$
    """)
    op.execute("UPDATE installation SET access_policy=(access_policy::jsonb - 'allow_multiple_departments')::text")
    op.drop_table("user_departments")
