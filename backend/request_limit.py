"""Bound request bodies before parsing or dispatching any API route."""
import asyncio

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers


class BodyLimit:
    limit = 8 * 1024 * 1024

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        too_large = JSONResponse({"detail": "Request too large"}, status_code=413)
        length = Headers(scope=scope).get("content-length", "0")
        if not length.isdecimal() or len(length) > 20 or int(length) > self.limit:
            return await too_large(scope, receive, send)

        # Also count actual bytes for chunked transfers. A bytearray avoids
        # retaining one Python object for every tiny chunk.
        body = bytearray()
        try:
            async with asyncio.timeout(60):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > self.limit:
                        return await too_large(scope, receive, send)
                    body.extend(chunk)
                    if not message.get("more_body"):
                        break
        except TimeoutError:
            timeout = JSONResponse({"detail": "Request timeout"}, status_code=408)
            return await timeout(scope, receive, send)

        async def replay():
            nonlocal body
            if body is None:
                return await receive()
            data, body = bytes(body), None
            return {"type": "http.request", "body": data}

        await self.app(scope, replay, send)
