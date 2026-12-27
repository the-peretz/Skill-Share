"""Run inside the test API container with the disposable database."""

import asyncio
import json
import sys

from fastapi import HTTPException
from starlette.requests import Request

from identity import Approval, approve, authenticated, edit_user, Changes


async def main():
    admin, token, code = json.load(sys.stdin)
    request = Request({"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]})
    session = await authenticated(request)
    user = session[1]
    # Resume the request only once the administrator has revoked its session.
    await edit_user(user["id"], Changes(password="changed password"), admin)
    try:
        await approve(Approval(audience="cli", user_code=code), session)
    except HTTPException as exc:
        assert exc.status_code == 401
    else:
        raise AssertionError("Revoked session approved a pending device")


asyncio.run(main())
