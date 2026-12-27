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
        env.update({k: os.environ[k] for k in ("DATABASE_URL", "PUBLIC_ORIGIN")})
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
        query = "SELECT id FROM installation"
        installation = UUID(sql(query))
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
