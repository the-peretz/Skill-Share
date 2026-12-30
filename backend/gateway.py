"""Admin-managed model connection for a single API process."""
import asyncio
from dataclasses import asdict, dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import tempfile
from typing import Literal

from cryptography.fernet import Fernet
from sqlalchemy.exc import SQLAlchemyError
from fastapi import APIRouter, Depends, HTTPException
import httpx
from pydantic import Field, SecretStr

import identity
from database import engine
from secret_files import secret

router = APIRouter(prefix="/api/gateway", dependencies=[Depends(identity.admin)])
key_file = Path("/gateway/master.key")
# Hold through commit and publication so evaluation cannot finalize in between.
change_lock = asyncio.Lock()
allowed = {entry.strip().rstrip("/") for entry in os.getenv("MODEL_ALLOWED_BASE_URLS", "").split(",")}


@dataclass(frozen=True)
class Connection:
    base_url: str
    model: str
    key: str = field(repr=False)

    def endpoint(self):
        if (not re.fullmatch(r"https?://[a-zA-Z0-9.\[\]:_-]+(?:/[a-zA-Z0-9._~-]+)*", self.base_url)
                or any(segment in (".", "..") for segment in self.base_url.split("/"))
                or not self.model.strip()):
            raise ValueError()
        url = httpx.URL(self.base_url + "/chat/completions")
        if not url.host or url.port == 0 or url.raw_host.decode() != url.host or (url.port or 443) > 65535:
            raise ValueError()
        return url


active: Connection | None = None
managed = False


def cipher(*, create=False):
    external = os.getenv("MODEL_ENCRYPTION_KEY_FILE")
    path = Path(external) if external else key_file
    if create and not external and not path.exists():
        # Publish a complete, private key without ever replacing an existing one.
        with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
            temp.write(Fernet.generate_key())
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, path)
    return Fernet(path.read_bytes().strip())


async def configure(conn):
    global active, managed, LONG_ANSWER
    LONG_ANSWER = output_limit()
    base, model = os.getenv("MODEL_BASE_URL", ""), os.getenv("MODEL_NAME", "")
    key = secret("MODEL_API_KEY")
    managed = bool(base or model or key)
    row = (await identity.query(conn, "SELECT id, gateway_ciphertext FROM installation")).one()
    try:
        if managed:
            active = Connection(base.rstrip("/"), model, key)
        elif row.gateway_ciphertext is not None:
            data = json.loads(cipher().decrypt(row.gateway_ciphertext))
            if data.pop("installation") != str(row.id):
                raise ValueError()
            active = Connection(**data)
        else:
            active = None
            if os.getenv("MODEL_ENCRYPTION_KEY_FILE"):
                cipher()
        if active:
            active.endpoint()
    except Exception:
        raise RuntimeError("Cannot load the model configuration. Check the gateway encryption key "
                           "and operator settings. See docs/operations.md.") from None


async def persist(conn, installation, candidate):
    encrypted = None
    if candidate:
        payload = dict(installation=str(installation), **asdict(candidate))
        try:
            encrypted = cipher(create=True).encrypt(json.dumps(payload).encode())
        except (ValueError, OSError):
            raise HTTPException(503, "Check the gateway encryption key and private volume.") from None
    await identity.query(conn, "UPDATE installation SET gateway_ciphertext=:value", value=encrypted)


def public(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip not in ipaddress.ip_network("2000::/3"):
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


async def destination(connection):
    url = connection.endpoint()
    if managed or connection.base_url in allowed:
        return url
    denied = HTTPException(422, "Use a public HTTPS base URL or ask the operator to allow this exact local URL.")
    if url.scheme != "https":
        raise denied
    answers = await asyncio.get_running_loop().getaddrinfo(
        url.host, url.port or 443, type=socket.SOCK_STREAM)
    if not answers or not all(public(row[4][0]) for row in answers):
        raise denied
    # Connect to the validated address, preserving Host and TLS verification.
    return url.copy_with(host=answers[0][4][0])


# Output tokens requested for drafts, reviews and replacement files. Set by configure().
LONG_ANSWER = 8000


def output_limit():
    value = os.getenv("MODEL_MAX_OUTPUT_TOKENS") or "8000"
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 512 <= int(value) <= 32000:
        raise RuntimeError("Set MODEL_MAX_OUTPUT_TOKENS to a whole number from 512 to 32000")
    return int(value)


class AnswerTooLong(ValueError):
    def __init__(self):
        super().__init__("The answer was longer than the limit")


# Connections that last worked with max_completion_tokens and no temperature.
completion_form: set[tuple[str, str]] = set()


async def complete(connection, instruction, prompt, limit=None):
    """Ask for a short answer, or pass limit to ask for a long one."""
    long, limit = limit is not None, limit or 512
    original = connection.endpoint()
    data = {"model": connection.model, "messages": [{"role": "system", "content": instruction},
                                                    {"role": "user", "content": prompt}]}
    headers = {"Host": original.netloc.decode(), "Accept-Encoding": "identity"}
    if connection.key:
        headers["Authorization"] = "Bearer " + connection.key
    # Long answers take longer to write and need more room once escaped as JSON.
    seconds, size = (240, 512 * 1024) if long else (30, 65536)
    known = (connection.base_url, connection.model)
    first = known in completion_form
    async with asyncio.timeout(seconds):
        async with httpx.AsyncClient(timeout=seconds - 5, trust_env=False, follow_redirects=False) as client:
            for newer in (first, not first):
                # max_completion_tokens also counts hidden reasoning, so leave room for it.
                options = ({"max_completion_tokens": limit + 4096} if newer
                           else {"max_tokens": limit, "temperature": 0})
                target = await destination(connection)
                async with client.stream("POST", target, json={**data, **options}, headers=headers,
                                         extensions={"sni_hostname": original.host}) as response:
                    if response.status_code == 400 and newer == first:
                        # Read a little of the error, only to see whether it refuses our parameters.
                        error = bytearray()
                        async for part in response.aiter_raw():
                            error.extend(part)
                            if len(error) >= 4096:
                                break
                        if any(name in error[:4096] for name in
                               (b"max_tokens", b"max_completion_tokens", b"temperature")):
                            continue
                    if response.status_code != 200:
                        raise ValueError()
                    raw = bytearray()
                    async for part in response.aiter_raw():
                        raw.extend(part)
                        if len(raw) > size:
                            raise ValueError()
                break
    # Long calls can be refused for their size, so they do not decide how evaluation is asked.
    if not long:
        (completion_form.add if newer else completion_form.discard)(known)
    body = json.loads(raw)
    choice, = body["choices"]
    if choice["finish_reason"] == "length":
        raise AnswerTooLong()
    if newer:
        # Hold the visible answer to the limit when the provider counts reasoning separately.
        usage = body.get("usage") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
        if reasoning is not None and usage["completion_tokens"] - reasoning > limit:
            raise AnswerTooLong()
    message = choice["message"]
    content = message["content"]
    # Without that count, allow eight characters for each token.
    if newer and reasoning is None and isinstance(content, str) and len(content) > limit * 8:
        raise AnswerTooLong()
    if (choice["finish_reason"] != "stop" or message["role"] != "assistant"
            or not isinstance(content, str) or not content.strip()
            or (connection.key and connection.key in content)):
        raise ValueError("Incomplete or unsafe response")
    return content


class Draft(identity.Input):
    base_url: str = Field(min_length=1, max_length=1024)
    model: str = Field(min_length=1, max_length=256, pattern=r"^[^\s\x00-\x1f]+$")
    key_action: Literal["keep", "replace", "remove"]
    key: SecretStr | None = None

    def connection(self):
        base = self.base_url.rstrip("/")
        key = self.key.get_secret_value() if self.key else ""
        if self.key_action == "keep":
            if not active or not active.key or base != active.base_url:
                raise HTTPException(422, "Replace or remove the saved key when changing the base URL.")
            key = active.key
        elif self.key_action == "replace":
            if not re.fullmatch(r"[!-~]{1,4096}", key):
                raise HTTPException(422, "Enter an API key without spaces.")
        else:
            key = ""
        if key and (key in base.split("/") or key == self.model or
                    (len(key) >= 8 and (key in base or key in self.model))):
            raise HTTPException(422, "Keep the API key out of the base URL and model ID.")
        candidate = Connection(base, self.model, key)
        try:
            candidate.endpoint()
        except (ValueError, httpx.InvalidURL):
            raise HTTPException(422, "Enter an API base URL without credentials, query or fragment.") from None
        return candidate


@router.get("")
async def status():
    return {"enabled": bool(active), "managed": managed, "has_key": bool(active and active.key),
            "base_url": active.base_url if active else "", "model": active.model if active else ""}


def editable():
    if managed:
        raise HTTPException(409, "This gateway is managed by the operator.")


async def probe(body):
    editable()
    candidate = body.connection()
    try:
        await complete(candidate, "This is a connection test.", "Reply with OK.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Connection test failed. Check the base URL, model ID and API key.") from None
    return candidate


@router.post("/test")
async def test(body: Draft):
    await probe(body)
    return {"ok": True}


async def write_settings(session, previous, candidate):
    _, actor, digest = session
    async with engine.begin() as conn:
        # Use the same lock order as account edits. A slow probe holds no locks.
        installation = (await identity.query(conn, "SELECT id FROM installation FOR UPDATE")).scalar_one()
        if not (await identity.query(conn, """
            SELECT id FROM users WHERE id=:uid AND active AND is_admin FOR UPDATE
        """, uid=actor["id"])).first():
            raise HTTPException(403, "Administrator required")
        await identity.lock_portal_session(conn, actor["id"], digest)
        if previous is not active:
            raise HTTPException(409, "Gateway settings changed. Refresh and try again.")
        action = "gateway.save" if candidate else "gateway.disable"
        await identity.audit(conn, actor["id"], action, "portal")
        await persist(conn, installation, candidate)


async def commit(session, previous, candidate):
    global active
    async with change_lock:
        try:
            await write_settings(session, previous, candidate)
        except SQLAlchemyError:
            raise HTTPException(503, "Gateway update could not be confirmed. Refresh and try again.") from None
        active = candidate
        return await status()


@router.post("")
async def save(body: Draft, session=Depends(identity.authenticated)):
    previous = active
    candidate = await probe(body)
    return await commit(session, previous, candidate)


@router.post("/disable")
async def disable(session=Depends(identity.authenticated)):
    editable()
    return await commit(session, active, None)
