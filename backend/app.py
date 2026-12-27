import asyncio
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from asyncpg import PostgresError
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


config = Config()
config.set_main_option("script_location", "migrations")
head = ScriptDirectory.from_config(config).get_current_head()
engine = create_async_engine(
    "postgresql+asyncpg://postgres@/skillshare?host=/var/run/postgresql",
    poolclass=NullPool,
    connect_args={"timeout": 2},
)


def migrate(connection):
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with asyncio.timeout(20), engine.begin() as connection:
        await connection.run_sync(migrate)
    yield
    await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.get("/health/live")
async def live():
    return {"status": "live"}


@app.get("/health/ready")
async def ready():
    try:
        async with asyncio.timeout(2), engine.connect() as connection:
            result = await connection.execute(
                text("""
                    SELECT installation.id FROM installation, alembic_version
                    WHERE installation.singleton AND alembic_version.version_num = :head
                """),
                {"head": head},
            )
            if result.scalar_one() is None:
                raise HTTPException(503, "unavailable")
    except (OSError, PostgresError, SQLAlchemyError) as error:
        raise HTTPException(503, "unavailable") from error
    return {"status": "ready"}
