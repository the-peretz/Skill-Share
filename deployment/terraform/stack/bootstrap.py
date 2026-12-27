"""Private, one-shot ECS tasks. Credentials must never appear in task output."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import ssl
import sys
from base64 import b64encode
from urllib.parse import urlsplit

OWNER = "skillshare_owner"
RUNTIME = "skillshare_runtime"


def password(variable, role):
    url = urlsplit(os.environ[variable])
    if (
        url.scheme not in ("postgresql", "postgresql+asyncpg")
        or url.username != role
        or not url.hostname
        or url.hostname != os.environ["RDS_HOST"]
        or url.port not in (None, 5432)
        or url.path != "/skillshare"
        or url.query
        or url.fragment
        or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", url.password or "")
    ):
        raise ValueError("Unexpected generated database URL")
    return url.password


async def connect(user, credential):
    import asyncpg

    context = ssl.create_default_context(cafile=os.environ["DATABASE_CA_FILE"])
    return await asyncpg.connect(
        host=os.environ["RDS_HOST"],
        port=5432,
        database="skillshare",
        user=user,
        password=credential,
        ssl=context,
        timeout=15,
        command_timeout=30,
    )


def verifier(credential):
    # PostgreSQL SCRAM verifier for generated ASCII credentials. This keeps
    # plaintext passwords out of role DDL and server-side statement logs.
    salt = secrets.token_bytes(16)
    rounds = 32768
    key = hashlib.pbkdf2_hmac("sha256", credential.encode("ascii"), salt, rounds)
    stored = hashlib.sha256(hmac.digest(key, b"Client Key", "sha256")).digest()
    server = hmac.digest(key, b"Server Key", "sha256")
    a, b, c = (b64encode(value).decode("ascii") for value in (salt, stored, server))
    return f"SCRAM-SHA-256${rounds}:{a}${b}:{c}"


async def provision():
    roles = {OWNER: password("MIGRATION_URL", OWNER), RUNTIME: password("RUNTIME_URL", RUNTIME)}
    dba = json.loads(os.environ["DBA_JSON"])
    if dba["username"] != "skillshare_dba" or not dba["password"] or roles[OWNER] == roles[RUNTIME]:
        raise ValueError("Invalid role credentials")
    db = await connect(dba["username"], dba["password"])
    try:
        async with db.transaction():
            count = await db.fetchval(
                "SELECT count(*) FROM pg_roles WHERE rolname IN ($1, $2)", OWNER, RUNTIME
            )
            if count == 0:
                # Match deployment/bootstrap.sql for a new dedicated database.
                for role, secret in roles.items():
                    await db.execute(f"CREATE ROLE {role} LOGIN PASSWORD '{verifier(secret)}'")
                await db.execute("""
                    REVOKE ALL ON DATABASE skillshare FROM PUBLIC;
                    GRANT CONNECT ON DATABASE skillshare TO skillshare_owner, skillshare_runtime;
                    REVOKE ALL ON SCHEMA public FROM PUBLIC;
                    GRANT USAGE, CREATE ON SCHEMA public TO skillshare_owner;
                    GRANT USAGE ON SCHEMA public TO skillshare_runtime;
                """)
            elif count != 2:
                raise RuntimeError("Incomplete database role pair")
    finally:
        await db.close()
    # Never rotate existing passwords. A mismatch must halt deployment.
    for role, secret in roles.items():
        connection = await connect(role, secret)
        await connection.close()


def secrets_manager():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "secretsmanager",
        region_name=os.environ["AWS_REGION"],
        config=Config(connect_timeout=5, read_timeout=10, retries={"total_max_attempts": 2}),
    )


async def setup():
    db = await connect(RUNTIME, password("DATABASE_URL", RUNTIME))
    try:
        async with db.transaction():
            # Same token format, digest and expiry as identity.issue_setup.
            token = secrets.token_urlsafe()
            changed = await db.fetchval(
                """
                UPDATE installation SET setup_digest = $1, setup_expires = now() + interval '10 minutes'
                WHERE NOT initialized RETURNING id
            """,
                hashlib.sha256(token.encode()).digest(),
            )
            if changed:
                # Roll back token issuance if the secret cannot be delivered.
                await asyncio.to_thread(
                    secrets_manager().put_secret_value,
                    SecretId=os.environ["SETUP_SECRET_ARN"],
                    SecretString=token,
                )
    finally:
        await db.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        if sys.argv[1:] == ["setup"]:
            asyncio.run(setup())
        elif not sys.argv[1:]:
            asyncio.run(provision())
        else:
            raise ValueError("Unexpected arguments")
    except Exception:  # noqa: BLE001 - never log credential-bearing database or AWS exceptions
        sys.exit(
            "Private task failed. Check network access, database roles, TLS and secret configuration."
        )
