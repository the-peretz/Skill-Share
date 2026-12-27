"""Check malformed scanner responses inside the disposable API container."""
from checks import validate_scan

manifest = {"SKILL.md": "a" * 64, "other": "d" * 64}
good = {p: {"digest": digest, "safe": True, "findings": []} for p, digest in manifest.items()}
assert validate_scan(manifest, good) == {}
for invalid in (None, {}, {"SKILL.md": good["SKILL.md"]},
                dict(good, other={"digest": "abc", "safe": True}),
                dict(good, other={"digest": "def", "safe": 1})):
    try:
        validate_scan(manifest, invalid)
    except ValueError:
        continue
    raise AssertionError("Unexpected scan success")

# Verify pinned resolution without contacting an external provider.
import asyncio
from unittest.mock import patch
import gateway
from fastapi import HTTPException


async def destinations():
    endpoint = gateway.Connection("https://gateway.invalid:8443/v1", "fixture", "")
    loop = asyncio.get_running_loop()
    answers = [(None, None, None, None, ("8.8.8.8", 8443))]
    with patch.object(loop, "getaddrinfo", return_value=answers):
        assert str(await gateway.destination(endpoint)) == "https://8.8.8.8:8443/v1/chat/completions"
        answers.append((None, None, None, None, ("10.0.0.1", 8443)))
        try:
            await gateway.destination(endpoint)
        except HTTPException as exc:
            assert exc.status_code == 422
        else:
            raise AssertionError("Mixed DNS answers were accepted")


asyncio.run(destinations())

from types import SimpleNamespace
import worker


async def changed_gateway():
    original = gateway.Connection("https://gateway.invalid", "fixture", "")
    job = SimpleNamespace(id=1, manifest={}, attempts=1, cases=[
        {"input": "first", "contains": ["OK"]}, {"input": "last", "contains": ["OK"]}])

    async def generate(connection, instruction, prompt):
        assert connection is original
        if prompt == "last":
            gateway.active = None
        return "OK"

    with patch.object(gateway, "active", original), patch.object(gateway, "complete", generate), \
            patch.object(worker.storage, "verified", return_value={"SKILL.md": "demo"}), \
            patch.object(worker.checks, "scan", return_value={}):
        assert (await worker.check(job, original))[:3] == ("passed", "error", [])


asyncio.run(changed_gateway())
