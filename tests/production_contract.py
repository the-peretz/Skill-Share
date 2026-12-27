"""Exercise real publication SQL with synthetic records rolled back at exit."""
import asyncio
from contextlib import asynccontextmanager
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from database import engine
from identity import query, user_by_id
import marketplace
import mcp_server


async def check():
    case = TestCase()
    async with engine.connect() as conn:
        async def admin(name):
            uid = (await query(conn, """
                INSERT INTO users (email, name, password_hash, is_admin)
                VALUES (:name, :name, 'fixture', true) RETURNING id
            """, name=name)).scalar_one()
            return dict(await user_by_id(conn, uid), mcp_scopes=["author", "reviewer"])

        owner, author, reviewer = [await admin(name) for name in ("owner", "author", "reviewer")]
        await query(conn, "INSERT INTO skills (slug, owner_id) VALUES ('example', :uid)", uid=owner["id"])
        body = marketplace.Submission(slug="example", name="Example", description="Example",
                                      version="1.0.0", files={"SKILL.md": "Example"},
                                      cases=[dict(input="A", contains=["B"])])
        # Keep every operation in the test transaction and avoid package writes.
        @asynccontextmanager
        async def connection(self):
            yield conn

        with patch.object(engine.__class__, "begin", connection), \
             patch.object(engine.__class__, "connect", connection), \
             patch.object(marketplace.storage.store, "put"):
            vid = (await marketplace.submit(body, author))["id"]
            args = dict(slug=body.slug, version_id=vid, decision="approved")
            with case.assertRaises(HTTPException) as denied:
                await mcp_server.workflow(author, "review", args)
            assert denied.exception.status_code == 403
            decision = mcp_server.Decision(**args)
            with case.assertRaises(HTTPException) as denied:
                await marketplace.review(body.slug, decision.version_id, decision, author)
            assert denied.exception.status_code == 403
            await query(conn, """
                UPDATE skill_versions SET decision='approved', scan='passed', coverage=manifest,
                    evaluation='passed', passed=1, case_results='{true}' WHERE id=:id
            """, id=vid)
            for actor in (None, author["id"]):
                await query(conn, "UPDATE skill_versions SET approved_by=:actor WHERE id=:id",
                            id=vid, actor=actor)
                await marketplace.activate(conn, body.slug, vid)
                row = await marketplace.visible_version(author, body.slug, vid, False)
                assert row["status"] == row["decision"] == "pending"
                assert row["approval_blocked"]
            await query(conn, "UPDATE skill_versions SET submitted_by=NULL WHERE id=:id", id=vid)
            with case.assertRaises(HTTPException) as denied:
                await mcp_server.workflow(reviewer, "review", args)
            assert denied.exception.status_code == 403
            await query(conn, "UPDATE skill_versions SET submitted_by=:actor WHERE id=:id",
                        id=vid, actor=author["id"])
            assert not (await marketplace.visible_version(reviewer, body.slug, vid, False))["approval_blocked"]
            assert (await mcp_server.workflow(reviewer, "review", args))["status"] == "released"


asyncio.run(check())
