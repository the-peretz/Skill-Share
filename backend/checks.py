"""Bounded service calls. Never follow redirects or log payloads."""
import asyncio
import json
import urllib.request

import gateway


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(url, data):
    headers = {"Content-Type": "application/json"}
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
    if not gateway.active:
        raise ValueError("Model unavailable")
    return await gateway.complete(gateway.active, instruction, prompt)
