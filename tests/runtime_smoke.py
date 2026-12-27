"""Exercise a disposable installation using Docker Compose and the standard library."""

import json
import os
from pathlib import Path
import signal
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
from uuid import UUID, uuid4


ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT / "docker-compose.yml"
PROJECT = f"skillshare-test-{uuid4().hex}"
HTTP = build_opener(ProxyHandler({}))


def compose(*args, timeout=30):
    # Never route test submissions to a developer's configured providers.
    env = {k: v for k, v in os.environ.items()
           if k in ("HOME", "PATH", "TMPDIR", "XDG_RUNTIME_DIR") or k.startswith("DOCKER_")}
    if STACK == ROOT / "deployment/compose.yaml":
        # deployment_smoke explicitly supplies fixture values for interpolation.
        env.update({k: os.environ[k] for k in ("DATABASE_URL_FILE", "MIGRATION_DATABASE_URL_FILE",
                                                         "PUBLIC_ORIGIN", "TLS_CHAIN_FILE", "TLS_KEY_FILE")})
    env.update(API_PORT="0", WEB_PORT="0", COMPOSE_PARALLEL_LIMIT="1")
    result = subprocess.run(
        ["docker", "compose", "--env-file", os.devnull, "-f", str(STACK), "-p", PROJECT, *args],
        cwd=ROOT, env=env,
        text=True, stdout=subprocess.PIPE, check=True, timeout=timeout,
    )
    return result.stdout.strip()


def sql(statement, database="skillshare"):
    return compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", database,
                   "-At", "-v", "ON_ERROR_STOP=1", "-c", statement)


def probe(origin, endpoint, status, body):
    try:
        response = HTTP.open(f"http://{origin}/health/{endpoint}", timeout=4)
    except HTTPError as error:
        response = error
    with response:
        if response.status != status:
            raise AssertionError(f"{endpoint} returned HTTP {response.status}, expected {status}")
        actual = response.status, json.load(response)
        if actual != (status, body):
            raise AssertionError(f"{endpoint} returned {actual}")


def check_ready():
    origin = compose("port", "api", "8000")
    if not origin.startswith("127.0.0.1:"):
        raise AssertionError(f"Unexpected bind address {origin}")
    probe(origin, "live", 200, {"status": "live"})
    probe(origin, "ready", 200, {"status": "ready"})
    return origin


def shutdown(*_):
    raise SystemExit(1)


def main():
    if not STACK.is_file():
        raise AssertionError("Missing Compose installation")
    signal.signal(signal.SIGTERM, shutdown)
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "60", timeout=300)
        check_ready()
        compose("exec", "-T", "api", "python", "-c", """
import asyncio
import asyncpg
from database import engine
from sqlalchemy import text

async def check():
    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT current_user")) == "skillshare_owner"
        assert not await connection.scalar(text(
            "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls "
            "OR pg_has_role('postgres', 'MEMBER') FROM pg_roles WHERE rolname=current_user"))
    for user, database in (("postgres", "skillshare"), ("skillshare_owner", "postgres")):
        try:
            await asyncpg.connect(host="/var/run/postgresql", user=user, database=database, timeout=3)
        except asyncpg.InvalidAuthorizationSpecificationError:
            continue
        raise AssertionError("peer authentication did not restrict access")

asyncio.run(check())
""")
        query = "SELECT id FROM installation"
        installation = UUID(sql(query))
        # Reproduce the previous dedicated volume: postgres owns every table
        # and the application role has never been provisioned.
        compose("stop", "api")
        sql("REASSIGN OWNED BY skillshare_owner TO postgres; "
            "DROP OWNED BY skillshare_owner; DROP ROLE skillshare_owner")
        assert sql("SELECT tableowner FROM pg_tables WHERE tablename='installation'") == "postgres"
        compose("exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                "-d", "skillshare", "-f", "/docker-entrypoint-initdb.d/bootstrap.sql")
        assert sql("SELECT tableowner FROM pg_tables WHERE tablename='installation'") == "skillshare_owner"
        compose("down")
        compose("up", "--wait", "--wait-timeout", "60", timeout=90)
        origin = check_ready()
        if UUID(sql(query)) != installation:
            raise AssertionError("Installation ID changed after restart")
        sql("ALTER TABLE installation RENAME TO missing")
        probe(origin, "ready", 503, {"detail": "unavailable"})
        sql("ALTER TABLE missing RENAME TO installation")
        sql("ALTER DATABASE skillshare ALLOW_CONNECTIONS false", "postgres")
        probe(origin, "ready", 503, {"detail": "unavailable"})
        sql("ALTER DATABASE skillshare ALLOW_CONNECTIONS true", "postgres")
        check_ready()
        compose("stop", "db")
        probe(origin, "live", 200, {"status": "live"})
        probe(origin, "ready", 503, {"detail": "unavailable"})
        compose("start", "db")
        deadline = time.monotonic() + 30
        while True:
            try:
                check_ready()
                break
            except AssertionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
    except Exception:
        print(compose("logs", "--tail", "40"))
        raise
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Runtime smoke test passed")


if __name__ == "__main__":
    main()
