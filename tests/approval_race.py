"""Run inside the test API container with the disposable database."""

import asyncio
import json
import sys

from fastapi import HTTPException
from starlette.requests import Request

from identity import Approval, approve, authenticated, edit_user, Changes


async def main():
    admin_token, token, code = json.load(sys.stdin)
    admin_request = Request({"type": "http", "headers": [(b"authorization", f"Bearer {admin_token}".encode())]})
    admin_session = await authenticated(admin_request)
    admin = admin_session[1]
    request = Request({"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]})
    session = await authenticated(request)
    user = session[1]
    # Resume the request only once the administrator has revoked its session.
    await edit_user(user["id"], Changes(password="changed password"), admin, admin_session)
    try:
        await approve(Approval(audience="cli", user_code=code), session)
    except HTTPException as exc:
        assert exc.status_code == 401
    else:
        raise AssertionError("Revoked session approved a pending device")

    # A reset commits while a second self-edit waits with the old credentials.
    await edit_user(admin["id"], Changes(password="new owner password"), admin, admin_session)
    try:
        await edit_user(admin["id"], Changes(password="stale password"), admin, admin_session)
    except HTTPException as exc:
        assert exc.status_code == 401
    else:
        raise AssertionError("Revoked session overwrote an administrator password reset")


asyncio.run(main())
