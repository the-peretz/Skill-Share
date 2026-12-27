"""Schema management for local startup and the external one-shot migrator."""
import asyncio

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from database import engine, external

config = Config()
config.set_main_option("script_location", "migrations")
head = ScriptDirectory.from_config(config).get_current_head()


def migrate(connection):
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


async def check_role(connection, expected):
    restricted = await connection.scalar(text("""
        SELECT session_user = :expected AND current_user = session_user
            AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
            AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid)
            AND NOT has_database_privilege(current_database(), 'CREATE')
            AND (current_user = 'skillshare_owner' OR NOT (
                has_schema_privilege('public', 'CREATE')
                OR coalesce(has_table_privilege(to_regclass('public.alembic_version'), 'INSERT,UPDATE,DELETE,TRUNCATE'), false)
            ))
        FROM pg_roles WHERE rolname = current_user
    """), {"expected": expected})
    if not restricted:
        raise RuntimeError(f"Expected restricted {expected} database role")


async def upgrade():
    if not external:
        raise RuntimeError("Provide the migration database URL")
    async with engine.begin() as connection:
        await check_role(connection, "skillshare_owner")
        await connection.run_sync(migrate)
        await connection.execute(text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO skillshare_runtime"))
        await connection.execute(text(
            "REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM skillshare_runtime"))
        await connection.execute(text(
            "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO skillshare_runtime"))


if __name__ == "__main__":
    asyncio.run(upgrade())
