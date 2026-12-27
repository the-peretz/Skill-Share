"""Bounded, operator-configured service calls. Never follow redirects or log payloads."""
import asyncio
import json
import os
import urllib.parse
import urllib.request

base = os.getenv("MODEL_BASE_URL", "").rstrip("/")
model = os.getenv("MODEL_NAME", "")
key = os.getenv("MODEL_API_KEY", "")
enabled = bool(base and model)


def configure():
    if not (base or model or key):
        return
    try:
        url = urllib.parse.urlsplit(base)
        if (enabled and url.scheme in ("http", "https") and url.hostname
                and not (url.username or url.password or url.query or url.fragment)
                and model.strip() and not any(c.isspace() for c in base)):
            return
    except ValueError:
        pass
    raise RuntimeError("Set MODEL_BASE_URL to an HTTP(S) API base and MODEL_NAME, "
                       "or remove both and MODEL_API_KEY")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(url, data, token=""):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, json.dumps(data).encode(), headers)
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(req, timeout=25) as response:
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536:
            raise ValueError("Invalid response")
        return json.loads(raw)


def validate_scan(expected, result):
    if not isinstance(result, dict) or result.keys() != expected.keys() or not expected:
        raise ValueError("Incomplete scan")
    for name, digest in expected.items():
        row = result[name]
        if row.get("digest") != digest or type(row.get("safe")) is not bool:
            raise ValueError("Invalid scan")
    return all(row["safe"] for row in result.values())


async def scan(files, expected):
    result = await asyncio.to_thread(post, "http://scanner:8000/scan", files)
    return validate_scan(expected, result)


async def generate(instruction, prompt):
    data = {"model": model, "messages": [{"role": "system", "content": instruction},
                                        {"role": "user", "content": prompt}],
            "max_tokens": 512, "temperature": 0}
    async with asyncio.timeout(30):
        result = await asyncio.to_thread(post, base + "/chat/completions", data, key)
    choice, = result["choices"]
    message = choice["message"]
    content = message["content"]
    if (choice["finish_reason"] != "stop" or message["role"] != "assistant"
            or not isinstance(content, str) or not content.strip()):
        raise ValueError("Incomplete response")
    return content
