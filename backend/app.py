import asyncio
from contextlib import asynccontextmanager

from asyncpg import PostgresError
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database import engine, external
from request_limit import BodyLimit
from schema import check_role, head, migrate
import identity
import gateway
import connectors
import marketplace
import authoring
import drafts
import community
import distribution
import mcp_server
import mcp_oauth
import worker
import federation
import provider
import reporting
import analytics
import access
import scim


async def current_schema(connection):
    revisions = await connection.scalars(text("SELECT version_num FROM alembic_version LIMIT 2"))
    return revisions.all() == [head]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.oauth_registration = mcp_oauth.configure()
    connectors.configure()
    federation.configure()
    async with asyncio.timeout(20), engine.begin() as connection:
        if external:
            await check_role(connection, "skillshare_runtime")
            if not await current_schema(connection):
                raise RuntimeError("Run database migrations before starting the API")
        else:
            await connection.run_sync(migrate)
        await gateway.configure(connection)
        await provider.initialize(connection)
    tasks = [asyncio.create_task(work()) for work in (worker.run, connectors.run)]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.add_middleware(BodyLimit)
app.include_router(identity.router)
app.include_router(gateway.router)
app.include_router(connectors.router)
app.include_router(federation.router)
app.include_router(provider.router)
app.include_router(reporting.router)
app.include_router(analytics.router)
app.include_router(access.router)
app.include_router(scim.router)
app.add_exception_handler(scim.SCIMError, scim.error_response)
app.include_router(marketplace.router)
app.include_router(authoring.router)
app.include_router(drafts.router)
app.include_router(community.router)
app.include_router(distribution.router)
app.include_router(mcp_server.router)
app.include_router(mcp_oauth.router)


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
            if not await current_schema(connection) or not await connection.scalar(
                text("SELECT id FROM installation WHERE singleton")
            ):
                raise HTTPException(503, "unavailable")
    except (OSError, PostgresError, SQLAlchemyError) as error:
        raise HTTPException(503, "unavailable") from error
    return {"status": "ready"}
