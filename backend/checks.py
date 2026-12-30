"""Bounded service calls. Never follow redirects or log payloads."""
import asyncio
import json
import urllib.request

from analyzer import validate_scan
import gateway


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate scan evidence")
    return fields


def post(url, data):
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, json.dumps(data).encode(), headers)
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(req, timeout=25) as response:
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536:
            raise ValueError("Invalid response")
        if response.length not in (0, None):
            raise ValueError("Truncated scan response")
        return json.loads(raw, object_pairs_hook=unique_fields)


async def scan(files, expected):
    result = await asyncio.to_thread(post, "http://scanner:8000/scan", files)
    return validate_scan(expected, result)


async def generate(instruction, prompt, limit=None):
    if not gateway.active:
        raise ValueError("Model unavailable")
    return await gateway.complete(gateway.active, instruction, prompt, limit)
