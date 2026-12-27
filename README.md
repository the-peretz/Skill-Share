# Skill-Share

This first increment runs a local FastAPI service with PostgreSQL 16. It provides health checks and a persistent installation ID. Authentication, marketplace features, scanning and the web interface are still planned. See the [migration inventory](docs/migration.md) for the roadmap and release constraints.

## Start locally

Use a running Docker engine with Docker Compose v2.20 or newer. The first build downloads public images and Python packages. No provider credentials are needed.

```sh
docker compose up --build
```

In another terminal, check both endpoints.

```sh
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
```

Set `API_PORT` to a different port before startup if 8000 is busy. The API binds to host loopback. Liveness returns HTTP 200 while the service is running. Readiness checks the current Alembic revision and installation record on each request with a two-second timeout. It returns HTTP 503 if either check fails or PostgreSQL becomes unavailable.

Press Ctrl+C to stop the foreground stack. Run `docker compose down` to remove containers and the network. The database volume survives this command. Adding `--volumes` deletes the database and installation ID.

## Local trust boundary

Run a single API instance on a trusted development machine. PostgreSQL has networking disabled and listens only on a Unix socket in a project volume shared with the API. The image uses trust authentication for passwordless initialization. Any process with socket access can act as the database superuser, including the API running as an unprivileged Linux user. Keep the volume private and TCP disabled. This configuration is unsuitable for production or untrusted workloads.

On startup the API applies numbered Alembic migrations in a transaction. Revision 0001 creates one UUID for the installation. Restarting reuses the same record. A migration error aborts startup. Check `docker compose logs api db` for details.

## Integration test

Run `python3 tests/runtime_smoke.py` with Python 3.10 or newer and Docker Compose. The test creates a unique project with fresh volumes and an ephemeral loopback port. It checks clean startup, ID persistence across container recreation, a missing table, refused connections, database downtime and recovery. It removes its own stack, volumes and local API image on exit.
