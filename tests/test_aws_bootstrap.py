"""Exercise private task logic without AWS, a driver or a database."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "deployment/terraform/stack/bootstrap.py"
spec = importlib.util.spec_from_file_location("aws_bootstrap", SCRIPT)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)

HOST = "db.example.org"
OWNER = "skillshare_owner"
RUNTIME = "skillshare_runtime"
ENV = {
    "RDS_HOST": HOST,
    "DATABASE_CA_FILE": "/app/rds.pem",
    "DBA_JSON": json.dumps({"username": "skillshare_dba", "password": "fixture"}),
    "MIGRATION_URL": f"postgresql://{OWNER}:{'o' * 43}@{HOST}:5432/skillshare",
    "RUNTIME_URL": f"postgresql://{RUNTIME}:{'r' * 43}@{HOST}/skillshare",
    "SETUP_SECRET_ARN": "arn:aws:secretsmanager:us-east-1:000000000000:secret:setup",
}
ENV["DATABASE_URL"] = ENV["RUNTIME_URL"]


class PrivateTask(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = MagicMock()
        self.db.fetchval = AsyncMock(return_value=0)
        self.db.execute = AsyncMock()
        self.db.close = AsyncMock()
        self.login = AsyncMock(return_value=self.db)
        self.sm = MagicMock()
        for p in [
            patch.dict(os.environ, ENV, clear=True),
            patch.object(bootstrap, "connect", self.login),
            patch.object(bootstrap, "secrets_manager", return_value=self.sm),
        ]:
            p.start()
            self.addCleanup(p.stop)

    async def test_role_creation_and_rerun(self):
        await bootstrap.provision()
        self.assertEqual(
            [c.args[0] for c in self.login.await_args_list], ["skillshare_dba", OWNER, RUNTIME]
        )
        statements = str(self.db.execute.await_args_list)
        self.assertIn("GRANT USAGE, CREATE ON SCHEMA public TO skillshare_owner", statements)
        self.assertIn("REVOKE ALL ON DATABASE skillshare FROM PUBLIC", statements)
        self.assertNotIn("o" * 43, statements)
        self.db.execute.reset_mock()
        self.login.reset_mock()
        self.db.fetchval.return_value = 2
        await bootstrap.provision()
        self.db.execute.assert_not_called()
        self.assertEqual(self.login.await_count, 3)

    async def test_partial_state_or_wrong_target(self):
        self.db.fetchval.return_value = 1
        with self.assertRaises(RuntimeError):
            await bootstrap.provision()
        self.db.execute.assert_not_called()
        self.login.reset_mock()
        for malformed in [
            ENV["RUNTIME_URL"].replace(HOST, "other.invalid"),
            ENV["RUNTIME_URL"] + "?sslmode=disable",
            ENV["MIGRATION_URL"],
        ]:
            os.environ["RUNTIME_URL"] = malformed
            with self.assertRaises(ValueError):
                await bootstrap.provision()
        self.login.assert_not_called()

    async def test_existing_role_password_mismatch_stops_without_edits(self):
        self.db.fetchval.return_value = 2
        self.login.side_effect = [self.db, PermissionError("authentication failed")]
        with self.assertRaises(PermissionError):
            await bootstrap.provision()
        self.db.execute.assert_not_called()

    def test_private_entrypoint_failure(self):
        env = dict(ENV, DBA_JSON="private-invalid")
        result = subprocess.run(
            [sys.executable, "-B", SCRIPT],
            env=env,
            check=False,
            capture_output=True,
            timeout=10,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertNotIn("private-invalid", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    async def test_setup_secret(self):
        self.db.fetchval.return_value = "installation"
        await bootstrap.setup()
        token = self.sm.put_secret_value.call_args.kwargs["SecretString"]
        sql, digest = self.db.fetchval.call_args.args
        self.assertEqual(digest, hashlib.sha256(token.encode()).digest())
        self.assertIn("10 minutes", sql)
        self.assertIn("NOT initialized", sql)
        self.db.fetchval.return_value = None
        await bootstrap.setup()
        self.sm.put_secret_value.assert_called_once()

    async def test_private_failure(self):
        self.sm.put_secret_value.side_effect = RuntimeError("sensitive")
        self.db.fetchval.return_value = "installation"
        with self.assertRaises(RuntimeError):
            await bootstrap.setup()
        self.db.close.assert_awaited_once()
        self.assertIsNotNone(self.db.transaction.return_value.__aexit__.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
