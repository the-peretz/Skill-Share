import asyncio
from contextlib import asynccontextmanager

from asyncpg import PostgresError
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database import engine, external
from schema import check_role, head, migrate
import identity
import gateway
import connectors
import marketplace
import distribution
import mcp_server
import worker
import federation
import scim


@asynccontextmanager
async def lifespan(app: FastAPI):
    connectors.configure()
    federation.configure()
    async with asyncio.timeout(20), engine.begin() as connection:
        if external:
            await check_role(connection, "skillshare_runtime")
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            if revision != head:
                raise RuntimeError("Run database migrations before starting the API")
        else:
            await connection.run_sync(migrate)
        await gateway.configure(connection)
    tasks = [asyncio.create_task(work()) for work in (worker.run, connectors.run)]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.include_router(identity.router)
app.include_router(gateway.router)
app.include_router(connectors.router)
app.include_router(federation.router)
app.include_router(scim.router)
app.add_exception_handler(scim.SCIMError, scim.error_response)
app.include_router(marketplace.router)
app.include_router(distribution.router)
app.include_router(mcp_server.router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # FastAPI's default validation details may include user passwords and tokens.
    return JSONResponse({"detail": "Invalid request fields"}, status_code=422)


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
