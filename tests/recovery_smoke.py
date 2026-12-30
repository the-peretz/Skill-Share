"""Restore a disposable database and verify an unknown migration fails closed."""

import json
from pathlib import Path
import shlex
import signal
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request
import subprocess

from runtime_smoke import HTTP, PROJECT, ROOT, check_ready, compose, shutdown, sql


def request(origin, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(f"http://{origin}/api/{path}", json.dumps(body).encode() if body else None, headers)
    with HTTP.open(req, timeout=10) as response:
        return json.load(response)


def rehearsal_sql():
    """The SQL command from the restore rehearsal, read from the guide so they cannot drift."""
    guide = (ROOT / "docs/operations.md").read_text().partition("## Restore rehearsal")[2].partition("\n## ")[0]
    lines = guide.replace("\\\n", " ").splitlines()
    command, = [line for line in lines if line.startswith("docker compose exec -T db psql ")]
    # Undo the shell escaping of the dollar quotes, then drop "docker compose".
    return shlex.split(command.replace("\\$", "$"))[2:]


def recover(directory):
    origin = check_ready()
    installation = sql("SELECT id FROM installation")
    credentials = dict(email="admin@example.org", password="sample password")
    token = request(origin, "setup", dict(name="Admin", **credentials,
                    token=compose("exec", "-T", "api", "python", "-m", "identity")))["token"]
    sample = ROOT / "examples/meeting-summary"
    files = {"SKILL.md": (sample / "SKILL.md").read_text()}
    item = request(origin, "skills", dict(slug="summary", name="Summary", description="Notes",
                   version="1.0.0", files=files, cases=json.loads((sample / "cases.json").read_text())), token)
    compose("stop", "api")
    # No model calls. The loopback endpoint is also blocked by destination policy.
    run = ("run", "--rm", "--no-deps", "-T", "api", "python", "-c")
    compose(*run, """
import asyncio, gateway
from database import engine
from sqlalchemy import text
async def save():
    async with engine.begin() as conn:
        installation = await conn.scalar(text("SELECT id FROM installation"))
        await gateway.persist(conn, installation, gateway.Connection("https://127.0.0.1", "fixture", "fake"))
asyncio.run(save())
""")
    sql(f"""DELETE FROM skill_jobs WHERE version_id='{item["id"]}';
        UPDATE skill_versions SET status='released' WHERE id='{item["id"]}';
        INSERT INTO release_deliveries(version_id, channel, destination, attempts, lease, due)
        VALUES ('{item["id"]}', 'slack', 'old', 1, gen_random_uuid(), now()-interval '1 minute')""")
    backup = directory / "backup.dump"
    master = directory / "master.key"
    packages = directory / "packages"
    compose("exec", "-T", "db", "pg_dump", "-U", "postgres", "-Fc",
            "-f", "/tmp/backup.dump", "skillshare")
    compose("cp", "db:/tmp/backup.dump", str(backup))
    compose("cp", "api:/gateway/master.key", str(master))
    compose("cp", "api:/packages", str(packages))
    # Remove only this UUID-scoped test project's disposable volumes.
    compose("down", "--volumes", timeout=60)
    compose("up", "--wait", "--wait-timeout", "45", "db", timeout=60)
    assert sql("SELECT to_regclass('public.installation')") == ""
    compose("cp", str(backup), "db:/tmp/backup.dump")
    compose("exec", "-T", "db", "pg_restore", "-U", "postgres", "--no-owner", "--no-acl",
            "--role=skillshare_owner", "--single-transaction", "-d", "skillshare", "/tmp/backup.dump")
    assert sql("SELECT id FROM installation") == installation
    # docker cp maps ownership to the host operator. Allow container UID
    # 10001 to read these synthetic fixtures inside the private tempdir.
    master.chmod(0o444)
    (packages / item["id"]).chmod(0o444)
    override = directory / "restore.json"
    override.write_text(json.dumps({"services": {"api": {
        "environment": {"MODEL_ENCRYPTION_KEY_FILE": "/run/master.key"},
        "volumes": [f"{master}:/run/master.key:ro"]}}}))
    compose("run", "--rm", "--no-deps", "-T", "-v", f"{packages}:/backup:ro", "api",
            "python", "-c", "import shutil; shutil.copytree('/backup','/packages',dirs_exist_ok=True)")
    restored = ("-f", str(override))
    compose(*restored, "up", "--wait", "--wait-timeout", "60", "api", timeout=90)
    origin = check_ready()
    token = request(origin, "login", credentials)["token"]
    assert request(origin, "skills/summary/versions/" + item["id"], token=token)["files"] == files
    compose(*restored, "exec", "-T", "api", "python", "-c", """
import asyncio, gateway
from database import engine
async def verify():
    import connectors
    from unittest.mock import patch
    assert not gateway.key_file.exists()
    # An expired claim should be reclaimed. A changed destination must fail without sending.
    with patch.dict(connectors.destinations, {"slack":"https://hooks.slack.com/services/T/B/changed"}), patch.object(connectors, "request") as send:
        assert await connectors.process_one()
        send.assert_not_called()
    async with engine.connect() as conn:
        await gateway.configure(conn)
        assert gateway.active == gateway.Connection("https://127.0.0.1", "fixture", "fake")
asyncio.run(verify())
""")
    assert sql("SELECT status FROM release_deliveries") == "failed"
    # The rehearsal commands run last because they clear credentials and gateway settings.
    request(origin, "device", dict(audience="cli"))
    sql("""INSERT INTO oauth_codes(digest, portal, registration, challenge, scopes)
        SELECT 'code', digest, 'client', 'challenge', '{}' FROM sessions LIMIT 1""")
    assert sql("SELECT count(*) FROM oauth_codes") == "1"
    compose(*rehearsal_sql())
    for table in ("sessions", "oauth_codes", "devices", "oidc_flows"):
        assert sql(f"SELECT count(*) FROM {table}") == "0", table
    assert sql("SELECT gateway_ciphertext IS NULL AND setup_digest IS NULL FROM installation") == "t"
    try:
        request(origin, "skills", token=token)
    except HTTPError as error:
        assert error.code == 401, error.code
    else:
        raise AssertionError("A session survived the restore rehearsal")
    assert request(origin, "login", credentials)["token"]
    compose(*restored, "stop", "api")
    return restored


def main(directory):
    signal.signal(signal.SIGTERM, shutdown)
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose("build", "api", timeout=180)
        compose("up", "--wait", "--wait-timeout", "45", "db", timeout=60)
        compose("run", "--rm", "--no-deps", "-T", "api", "python", "-c", """
import asyncio
from schema import config, command, engine
def legacy(conn):
    config.attributes["connection"] = conn
    command.upgrade(config, "0014")
async def build():
    async with engine.begin() as conn:
        await conn.run_sync(legacy)
asyncio.run(build())
""")
        assert sql("SELECT version_num FROM alembic_version") == "0014"
        sql("""INSERT INTO departments(name) VALUES ('Legacy');
            INSERT INTO users(email,name,password_hash,department_id,managed_department_id)
            SELECT 'legacy@example.org','Legacy manager','unused',id,id FROM departments""")
        compose("up", "--build", "--wait", "--wait-timeout", "90", timeout=360)
        assert sql("""SELECT count(*) FROM users u JOIN user_departments m ON m.user_id=u.id
            WHERE u.department_id=m.department_id AND m.is_manager""") == "1"
        restored = recover(directory)
        version = sql("SELECT version_num FROM alembic_version")
        sql("UPDATE alembic_version SET version_num = 'unknown_revision'")
        try:
            compose(*restored, "up", "--wait", "--wait-timeout", "25", "api", timeout=45)
        except subprocess.CalledProcessError:
            logs = compose("logs", "api")
            if "unknown_revision" not in logs or "Application startup failed" not in logs:
                raise AssertionError("Expected Alembic startup failure") from None
        else:
            raise AssertionError("Unknown migration reached readiness")
        if sql("SELECT version_num FROM alembic_version") != "unknown_revision":
            raise AssertionError("Failed migration rewrote the schema version")
        if not version.isalnum():
            raise AssertionError("Unexpected fixture version")
        sql(f"UPDATE alembic_version SET version_num = '{version}'")
        compose(*restored, "up", "--wait", "--wait-timeout", "60", "api", timeout=90)
        check_ready()
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Backup restore and migration failure checks passed")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        main(Path(tmp))
