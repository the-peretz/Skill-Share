"""Runs only in the disposable deployment test. PostgreSQL is real, Secrets Manager is fake."""

import asyncio
import json
import os
from unittest import TestCase
from unittest.mock import MagicMock, patch

import asyncpg
import bootstrap

os.environ.pop("DATABASE_URL_FILE", None)
os.environ.update(
    DBA_JSON=json.dumps({"username": "skillshare_dba", "password": "fixture"}),
    RDS_HOST="db",
    MIGRATION_URL=f"postgresql://skillshare_owner:{'m' * 43}@db:5432/skillshare",
    RUNTIME_URL=f"postgresql://skillshare_runtime:{'r' * 43}@db:5432/skillshare",
    SETUP_SECRET_ARN="fixture",
)
os.environ["DATABASE_URL"] = os.environ["MIGRATION_URL"]

import schema
from identity import digest


async def check():
    await bootstrap.provision()
    await bootstrap.provision()
    with (
        patch.dict(os.environ, RUNTIME_URL=os.environ["RUNTIME_URL"].replace("r" * 43, "w" * 43)),
        TestCase().assertRaises(asyncpg.InvalidPasswordError),
    ):
        await bootstrap.provision()
    await schema.upgrade()
    os.environ["DATABASE_URL"] = os.environ["RUNTIME_URL"]
    db = await bootstrap.connect("skillshare_runtime", "r" * 43)
    try:
        assert await db.fetchval("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")
        assert not await db.fetchval("SELECT has_schema_privilege('public', 'CREATE')")
        secret = MagicMock()
        with patch.object(bootstrap, "secrets_manager", return_value=secret):
            await bootstrap.setup()
            token = secret.put_secret_value.call_args.kwargs["SecretString"]
            saved = await db.fetchval("""
                SELECT setup_digest FROM installation
                WHERE NOT initialized AND setup_expires BETWEEN now() AND now()+interval '10 minutes'
            """)
            assert saved == digest(token)
            await db.execute(
                "UPDATE installation SET initialized=true,setup_digest=NULL,setup_expires=NULL"
            )
            await bootstrap.setup()
            secret.put_secret_value.assert_called_once()
    finally:
        await db.close()


asyncio.run(check())
print("Guided TLS bootstrap, role verification, migration and setup passed")
