"""Run in the API image without network access or real credentials."""
from io import BytesIO
import json
import os
import sys
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import scanner
import storage

case = TestCase()
assert isinstance(storage.store, storage.Local)
assert "boto3" not in sys.modules
for config in ({"PACKAGE_STORAGE": "unknown"}, {"PACKAGE_STORAGE": "s3"},
               {"S3_BUCKET": "example"}, {"PACKAGE_STORAGE": "s3", "S3_BUCKET": "../bad",
                                          "AWS_REGION": "us-east-1"}):
    with patch.dict(os.environ, config, clear=True), case.assertRaises(ValueError):
        storage.configure()

from botocore.stub import Stubber
from botocore.exceptions import ClientError

with patch.dict(os.environ, {"PACKAGE_STORAGE": "s3", "AWS_REGION": "us-east-1",
                             "S3_BUCKET": "example-bucket", "AWS_ACCESS_KEY_ID": "fake",
                             "AWS_SECRET_ACCESS_KEY": "fake"}, clear=True):
    store = storage.configure()
    version = uuid4()
    files = {"SKILL.md": "你好"}
    expected = storage.manifest(files)
    assert scanner.scan(files)["SKILL.md"]["digest"] == expected["SKILL.md"]
    target = dict(Bucket="example-bucket", Key=f"packages/{version}")
    body = json.dumps(files, ensure_ascii=False).encode()
    put = dict(**target, Body=body, IfNoneMatch="*", ContentType="application/json")
    with Stubber(store.client) as stub, patch.object(storage, "store", store):
        stub.add_response("put_object", {}, put)
        stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412,
                              expected_params=put)
        for data in (body, b'{"SKILL.md":"changed"}', b" " * (7 * 1024 * 1024) + body):
            stub.add_response("get_object", {"Body": BytesIO(data)}, target)
        store.put(version, files)
        with case.assertRaises(ClientError):
            store.put(version, files)
        with case.assertRaises(ValueError):
            store.get("../bad")
        assert storage.verified(version, expected) == files
        for _ in range(2):
            with case.assertRaises(ValueError):
                storage.verified(version, expected)
        listing = dict(Bucket=target["Bucket"], Prefix=target["Key"])
        stub.add_response("list_object_versions", {
            "Versions":[dict(Key=target["Key"],VersionId="one"),
                        dict(Key=target["Key"]+"-other",VersionId="ignore")],
            "DeleteMarkers":[dict(Key=target["Key"],VersionId="marker")]}, listing)
        for value in ["one","marker"]:
            stub.add_response("delete_object", {}, dict(target, VersionId=value))
        store.delete(version)
        stub.add_response("list_object_versions", {}, listing)
        store.delete(version)
        stub.assert_no_pending_responses()

import database

for url in ("", "sqlite:///test", "postgresql://user:secret@host/db?ssl=disable",
            "postgresql://user:secret@/db", "postgresql://user:secret@host:bad/db"):
    with patch.dict(os.environ, {"DATABASE_URL": url}, clear=True), case.assertRaises(ValueError) as failure:
        database.settings()
    assert "secret" not in str(failure.exception)
with patch.dict(os.environ, {"DATABASE_URL": "postgresql://user:secret@host/db"}), case.assertRaises(ValueError):
    database.settings()
assert not os.path.exists("/run/secrets/migration_url")
print("Storage and configuration checks passed")


async def check_tls():
    from sqlalchemy import text
    async with database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT current_user")) == "skillshare_runtime"
        assert not await connection.scalar(text("""
            SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                OR pg_has_role('skillshare_owner', 'MEMBER')
                OR has_schema_privilege('public', 'CREATE')
                OR has_table_privilege('alembic_version', 'UPDATE')
                OR has_table_privilege('installation', 'TRUNCATE')
            FROM pg_roles WHERE rolname=current_user
        """))
        await connection.execute(text("UPDATE installation SET initialized=initialized"))
        assert await connection.scalar(text("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"))


import asyncio
asyncio.run(check_tls())
