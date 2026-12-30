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

import json
import os
import httpx


async def completion(replies, connection, **options):
    """Run one completion against canned provider replies and report what was sent."""
    sent, resolved, waits = [], [], []
    client, destination = httpx.AsyncClient, gateway.destination

    def handle(request):
        sent.append(json.loads(request.content))
        waits.append(request.extensions["timeout"]["read"])
        status, body = replies.pop(0)
        return httpx.Response(status, stream=httpx.ByteStream(json.dumps(body).encode()))

    async def resolve(value):
        resolved.append(value)
        return await destination(value)

    with patch.object(gateway, "managed", True), patch.object(gateway, "destination", resolve), \
            patch.object(gateway.httpx, "AsyncClient",
                         lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs)):
        try:
            result = await gateway.complete(connection, "System", "User", **options)
        except ValueError as error:
            result = error
    assert len(resolved) == len(sent)
    return result, sent, waits


def answer(content="OK", finish="stop", **usage):
    body = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}]}
    return 200, dict(body, usage=usage) if usage else body


async def limits_and_parameters():
    old = gateway.Connection("http://model.invalid/v1", "older", "")
    result, sent, waits = await completion([answer()], old)
    assert result == "OK" and sent[0]["max_tokens"] == 512 and sent[0]["temperature"] == 0
    result, sent, long_waits = await completion([answer("a" * 200000)], old, limit=8000)
    assert result == "a" * 200000 and sent[0]["max_tokens"] == 8000
    assert waits[0] < 30 < long_waits[0] < 270
    assert isinstance((await completion([answer("a" * 200000)], old))[0], ValueError)
    for content in ("partial provider text", "", None):
        result = (await completion([answer(content, "length")], old))[0]
        assert isinstance(result, gateway.AnswerTooLong)
        assert str(result) == "The answer was longer than the limit"

    new = gateway.Connection("http://model.invalid/v1", "newer", "")
    refusal = 400, {"error": {"message": "private provider text about max_tokens"}}
    # A failed retry is not remembered, and there is only one.
    result, sent, _ = await completion([refusal, refusal], new)
    assert isinstance(result, ValueError) and "private" not in str(result) and len(sent) == 2
    result, sent, _ = await completion([refusal, answer()], new)
    assert result == "OK" and sent[0]["max_tokens"] == 512
    assert sent[1]["max_completion_tokens"] == 4608
    assert not {"max_tokens", "temperature"} & set(sent[1])
    result, sent, _ = await completion([answer()], new, limit=8000)
    assert result == "OK" and len(sent) == 1 and sent[0]["max_completion_tokens"] == 12096
    # The headroom is for hidden reasoning, not for a longer visible answer.
    for total, outcome in ((812, str), (813, gateway.AnswerTooLong)):
        reply = answer(completion_tokens=total, completion_tokens_details={"reasoning_tokens": 300})
        assert isinstance((await completion([reply], new))[0], outcome)
    # A connection that changes back is detected and remembered again.
    result, sent, _ = await completion([refusal, answer()], new)
    assert result == "OK" and sent[1]["max_tokens"] == 512
    # Only a refusal that names a request parameter is tried again.
    for name in ("max_tokens", "max_completion_tokens", "temperature"):
        other = gateway.Connection("http://model.invalid/v1", name, "")
        reply = 400, {"error": {"message": f"Unsupported parameter: '{name}'"}}
        result, sent, _ = await completion([reply, answer()], other)
        assert result == "OK" and len(sent) == 2
    for body in ({}, {"error": {"message": "content rejected"}}, {"padding": "a" * 8192, "late": "temperature"}):
        other = gateway.Connection("http://model.invalid/v1", "unrelated", "")
        result, sent, _ = await completion([(400, body)], other)
        assert isinstance(result, ValueError) and len(sent) == 1
    # A long call may be tried again, but never changes the form of later short calls.
    capped = gateway.Connection("http://model.invalid/v1", "capped", "")
    for limit in (512, 8000):
        result, sent, waits = await completion([refusal, answer()], capped, limit=limit)
        assert result == "OK" and len(sent) == 2 and waits[0] > 30
        result, sent, _ = await completion([answer()], capped)
        assert result == "OK" and sent[0]["max_tokens"] == 512 and sent[0]["temperature"] == 0
    # A long call does not forget a remembered form either.
    result, sent, _ = await completion([refusal, answer()], capped)
    result, sent, _ = await completion([refusal, answer()], capped, limit=8000)
    assert result == "OK" and sent[1]["max_tokens"] == 8000
    result, sent, _ = await completion([answer()], capped)
    assert sent[0]["max_completion_tokens"] == 4608
    # Without a reasoning count, the newer form bounds the answer by its length.
    for usage in ({}, {"completion_tokens": 5000}):
        for length, outcome in ((4096, str), (4097, gateway.AnswerTooLong)):
            assert isinstance((await completion([answer("a" * length, **usage)], capped))[0], outcome)
    reply = answer("a" * 4097, completion_tokens=800, completion_tokens_details={"reasoning_tokens": 300})
    assert isinstance((await completion([reply], capped))[0], str)

    for status in (401, 429, 500):
        result, sent, _ = await completion([(status, {})], old)
        assert isinstance(result, ValueError) and len(sent) == 1


asyncio.run(limits_and_parameters())


async def output_setting():
    for value, expected in (("", 8000), ("512", 512), ("32000", 32000)):
        with patch.dict(os.environ, {"MODEL_MAX_OUTPUT_TOKENS": value}):
            assert gateway.output_limit() == expected
    for value in ("511", "32001", "-1", "8e3", "8_000", " 900", "many"):
        with patch.dict(os.environ, {"MODEL_MAX_OUTPUT_TOKENS": value}):
            try:
                await gateway.configure(None)
            except RuntimeError as error:
                assert "MODEL_MAX_OUTPUT_TOKENS" in str(error)
                continue
            raise AssertionError("Invalid output limit was accepted")


asyncio.run(output_setting())
