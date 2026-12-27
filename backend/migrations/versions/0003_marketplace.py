"""Immutable submissions and durable validation queue."""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        CREATE TABLE skills (
            slug text PRIMARY KEY,
            owner_id uuid NOT NULL REFERENCES users,
            team_id uuid REFERENCES teams,
            department_id uuid REFERENCES departments
        )
    """)
    op.execute("""
        CREATE TABLE skill_versions (
            id uuid PRIMARY KEY,
            sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            slug text NOT NULL REFERENCES skills,
            version text NOT NULL,
            name text NOT NULL,
            description text NOT NULL,
            manifest jsonb NOT NULL,
            cases jsonb NOT NULL CHECK (jsonb_array_length(cases) > 0),
            scan text NOT NULL DEFAULT 'pending',
            coverage jsonb,
            evaluation text NOT NULL DEFAULT 'pending',
            case_results boolean[] NOT NULL DEFAULT '{}',
            passed integer NOT NULL DEFAULT 0,
            decision text NOT NULL DEFAULT 'pending',
            status text NOT NULL DEFAULT 'pending',
            reason text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(slug, version)
        )
    """)
    op.execute("CREATE INDEX skill_history ON skill_versions(slug, sequence DESC)")
    op.execute("""
        CREATE TABLE skill_jobs (
            version_id uuid PRIMARY KEY REFERENCES skill_versions,
            lease uuid,
            due timestamptz NOT NULL DEFAULT now(),
            attempts integer NOT NULL DEFAULT 0
        )
    """)


def downgrade():
    for table in ("skill_jobs", "skill_versions", "skills"):
        op.drop_table(table)
