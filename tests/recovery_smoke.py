"""Restore a disposable database and verify an unknown migration fails closed."""

import signal
import subprocess

from runtime_smoke import PROJECT, check_ready, compose, shutdown, sql


def main():
    signal.signal(signal.SIGTERM, shutdown)
    print(f"Testing {PROJECT}", flush=True)
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "90", timeout=360)
        check_ready()
        key = sql("SELECT id FROM installation")
        version = sql("SELECT version_num FROM alembic_version")
        compose("stop", "api")
        # No backup material leaves the disposable database container.
        compose("exec", "-T", "db", "pg_dump", "-U", "postgres", "-Fc",
                "-f", "/tmp/backup.dump", "skillshare")
        sql("UPDATE installation SET id = gen_random_uuid()")
        if sql("SELECT id FROM installation") == key:
            raise AssertionError("Fixture did not change")
        compose("exec", "-T", "db", "pg_restore", "-U", "postgres", "--clean",
                "--if-exists", "--single-transaction", "-d", "skillshare", "/tmp/backup.dump")
        if sql("SELECT id FROM installation") != key:
            raise AssertionError("Restore did not preserve installation identity")
        sql("UPDATE alembic_version SET version_num = 'unknown_revision'")
        try:
            compose("up", "--wait", "--wait-timeout", "25", "api", timeout=45)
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
        compose("up", "--wait", "--wait-timeout", "60", "api", timeout=90)
        check_ready()
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Backup restore and migration failure checks passed")


if __name__ == "__main__":
    main()
