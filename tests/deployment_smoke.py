"""Exercise the deployment example against a disposable PostgreSQL TLS endpoint."""
from http.client import HTTPConnection, HTTPSConnection
import json
import os
from pathlib import Path
import signal
import ssl
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import runtime_smoke as runtime


def check_requests(client):
    path = "/health/live?code=fixture-private-query"
    client.request("GET", path)
    response = client.getresponse()
    assert response.status == 200
    response.read()
    if isinstance(client, HTTPSConnection):
        for header in ("Strict-Transport-Security", "Content-Security-Policy",
                       "X-Content-Type-Options", "Referrer-Policy", "Permissions-Policy"):
            assert response.getheader(header), header
    client.request("POST", "/api/login", headers={"Content-Length": str(8 * 1024 * 1024 + 1)})
    assert client.getresponse().status == 413
    client.close()
    client.request("POST", "/api/login", [b"x" * (1024 * 1024)] * 8 + [b"x"], encode_chunked=True)
    assert client.getresponse().status == 413
    client.close()


def check_guided_install():
    # Keep the manual upgrade fixture intact and use a fresh database on this
    # test project's private PostgreSQL server. No operator URL is accepted.
    runtime.compose("stop", "web", "api", timeout=60)
    for statement in (
        "ALTER DATABASE skillshare RENAME TO manual_fixture",
        "ALTER ROLE skillshare_owner RENAME TO manual_owner",
        "ALTER ROLE skillshare_runtime RENAME TO manual_runtime",
        "CREATE ROLE skillshare_dba LOGIN CREATEROLE PASSWORD 'fixture'",
        "CREATE DATABASE skillshare OWNER skillshare_dba",
    ):
        runtime.sql(statement, database="postgres")
    module = runtime.ROOT / "deployment/terraform/stack/bootstrap.py"
    contract = runtime.ROOT / "tests/aws_bootstrap_contract.py"
    print(runtime.compose("run", "--rm", "--no-deps", "-T", "-v", f"{module}:/app/bootstrap.py:ro",
                          "migrate", "python", "-c", contract.read_text(), timeout=90))


def main():
    signal.signal(signal.SIGTERM, runtime.shutdown)
    print(f"Testing {runtime.PROJECT}", flush=True)
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        cert, key = directory / "server.crt", directory / "server.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=db", "-addext", "subjectAltName=DNS:db,IP:127.0.0.1",
                        "-keyout", key, "-out", cert], check=True, timeout=15,
                       stderr=subprocess.PIPE)
        key.chmod(0o444)  # Disposable fixture only
        stack = runtime.ROOT / "deployment/compose.yaml"
        runtime_url, migration_url = directory / "runtime", directory / "migration"
        for path, role in ((runtime_url, "skillshare_runtime"), (migration_url, "skillshare_owner")):
            path.write_text(f"postgresql://{role}:fixture@db/skillshare\n")
            path.chmod(0o444)  # UID 10001 inside Docker, fake credentials only
        variables = {"TLS_CHAIN_FILE": str(cert), "TLS_KEY_FILE": str(key),
                     "DATABASE_URL_FILE": str(runtime_url),
                     "MIGRATION_DATABASE_URL_FILE": str(migration_url),
                     "PUBLIC_ORIGIN": "https://example.invalid"}
        # Never interpolate operator integration settings into the fixture.
        environment = {k: v for k, v in os.environ.items()
                       if k in ("HOME", "PATH", "TMPDIR", "XDG_RUNTIME_DIR") or k.startswith("DOCKER_")}
        with patch.dict(os.environ, {**environment, **variables}, clear=True), patch.object(runtime, "STACK", stack):
            config = json.loads(runtime.compose("-f", str(stack.with_name("https.yaml")),
                                                "config", "--format", "json"))
        assert set(config["services"]) == {"api", "web", "scanner", "migrate"}
        web = config["services"]["web"]
        assert [p["target"] for p in web["ports"]] == [8443]
        web["ports"] = ["127.0.0.1:0:8443"]
        api = config["services"]["api"]
        for service in config["services"].values():
            assert service["read_only"] and service["cap_drop"] == ["ALL"]
            assert "no-new-privileges:true" in service["security_opt"]
        assert all(v["target"] != "/var/run/postgresql" for v in api["volumes"])
        assert not config["services"]["scanner"].get("environment")
        migrate = config["services"]["migrate"]
        for service, source in ((api, "runtime_url"), (migrate, "migration_url")):
            assert [item["source"] for item in service["secrets"]] == [source]
            assert "DATABASE_URL" not in service["environment"]
            service["environment"]["DATABASE_CA_FILE"] = "/ca.crt"
            service.setdefault("volumes", []).append(f"{cert}:/ca.crt:ro")
        migrate["depends_on"] = {"db": {"condition": "service_healthy"}}
        bootstrap = runtime.ROOT / "deployment/bootstrap.sql"
        legacy = directory / "legacy.sql"
        legacy.write_text("CREATE ROLE previous; CREATE TABLE legacy (id bigint GENERATED ALWAYS AS IDENTITY); "
                          "ALTER TABLE legacy OWNER TO previous; INSERT INTO legacy DEFAULT VALUES;")
        upgrade = directory / "upgrade.sql"
        upgrade.write_text(r"\set legacy_owner previous" + "\n" + bootstrap.read_text())
        passwords = directory / "passwords.sql"
        passwords.write_text("ALTER ROLE skillshare_owner PASSWORD 'fixture'; "
                             "ALTER ROLE skillshare_runtime PASSWORD 'fixture';")
        api["ports"] = ["127.0.0.1:0:8000"]
        config["services"]["db"] = {
            "image": "postgres:16",
            "entrypoint": ["sh", "-ec", """
                install -m 600 -o postgres /key /tmp/key
                exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/cert -c ssl_key_file=/tmp/key
            """],
            "environment": {"POSTGRES_DB": "skillshare", "POSTGRES_PASSWORD": "fixture"},
            "volumes": [f"{cert}:/cert:ro", f"{key}:/key:ro",
                        f"{legacy}:/docker-entrypoint-initdb.d/00.sql:ro",
                        f"{upgrade}:/docker-entrypoint-initdb.d/01.sql:ro",
                        f"{passwords}:/docker-entrypoint-initdb.d/02.sql:ro"],
            "healthcheck": {"test": ["CMD", "pg_isready", "-h", "localhost", "-U", "postgres"],
                            "interval": "2s", "retries": 20},
        }
        with patch.object(runtime, "STACK", directory / "compose.json"):
            runtime.STACK.write_text(json.dumps(config))
            try:
                runtime.compose("up", "--build", "--wait", "--wait-timeout", "60", "web", timeout=300)
                origin = runtime.check_ready()
                runtime.sql("INSERT INTO alembic_version VALUES ('extra')")
                runtime.probe(origin, "ready", 503, {"detail": "unavailable"})
                runtime.compose("exec", "-T", "api", "python", "-c", """
import asyncio
from app import app, lifespan

async def check():
    try:
        async with lifespan(app):
            raise AssertionError("ambiguous schema reached startup")
    except RuntimeError as error:
        assert "migrations" in str(error)

asyncio.run(check())
""")
                runtime.sql("DELETE FROM alembic_version WHERE version_num='extra'")
                check_requests(HTTPConnection(origin, timeout=10))
                tls = ssl.create_default_context(cafile=str(cert))
                check_requests(HTTPSConnection(runtime.compose("port", "web", "8443"),
                                               context=tls, timeout=10))
                assert "fixture-private-query" not in runtime.compose("logs", "api", "web")
                runtime.compose("exec", "-T", "api", "python", "-c",
                                (runtime.ROOT / "tests/production_contract.py").read_text())
                print(runtime.compose("exec", "-T", "api", "python", "-c",
                                      (runtime.ROOT / "tests/storage_contract.py").read_text()))
                assert runtime.sql("SELECT tableowner FROM pg_tables WHERE tablename='legacy'") == "skillshare_owner"
                assert runtime.sql("SELECT id FROM legacy") == "1"
                # Granting the API role schema creation privileges must block startup.
                runtime.sql("GRANT CREATE ON SCHEMA public TO skillshare_runtime")
                runtime.compose("exec", "-T", "api", "python", "-c", """
import asyncio
from app import app, lifespan

async def check():
    try:
        async with lifespan(app):
            raise AssertionError("overprivileged API reached startup")
    except RuntimeError as error:
        assert "skillshare_runtime" in str(error)

asyncio.run(check())
""")
                runtime.sql("REVOKE CREATE ON SCHEMA public FROM skillshare_runtime")
                installation = runtime.sql("SELECT id FROM installation")
                runtime.compose("restart", "api")
                runtime.compose("up", "--wait", "--wait-timeout", "45", "api", timeout=60)
                runtime.check_ready()
                assert installation and installation == runtime.sql("SELECT id FROM installation")
                check_guided_install()
            finally:
                runtime.compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Deployment checks passed")


if __name__ == "__main__":
    main()
