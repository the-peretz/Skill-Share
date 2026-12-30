"""A leased PostgreSQL queue. No connection is held during network calls."""
import asyncio
import json
import logging

import checks
import gateway
from database import engine
from identity import audit, query
from marketplace import activate, lock_skill
import storage


async def claim():
    async with engine.begin() as conn:
        return (await query(conn, """
            WITH next AS (
                SELECT version_id FROM skill_jobs WHERE due <= now()
                ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE skill_jobs j SET attempts=attempts+1, lease=gen_random_uuid(), due=now()+interval '5 minutes'
            FROM next, skill_versions v
            WHERE j.version_id=next.version_id AND v.id=j.version_id
            RETURNING v.id, v.slug, v.version, v.cases, v.manifest, v.status, j.attempts, j.lease
        """)).first()


CHANGED = ("passed", "error", [], "Gateway changed during evaluation")


async def check(job, connection):
    if job.attempts > 3:
        return "error", "pending", [], "Check timed out"
    try:
        files = await asyncio.to_thread(storage.verified, job.id, job.manifest)
        async with asyncio.timeout(30):
            findings = await checks.scan(files, job.manifest)
            if findings:
                details = [f"{path} ({', '.join(codes)})" for path, codes in findings.items()]
                return "failed", "pending", [], "Static scan blocked " + ", ".join(details)
    except Exception:
        return "error", "pending", [], "Storage or scanner verification failed"
    if connection is not gateway.active:
        return CHANGED
    if not connection:
        return "passed", "unavailable", [], "Ask an administrator to configure the LLM gateway"
    results = []
    try:
        for case in job.cases:
            async with engine.connect() as conn:
                if not (await query(conn, """SELECT 1 FROM skill_jobs
                    WHERE version_id=:id AND lease=:lease""", id=job.id, lease=job.lease)).first():
                    return None
            output = await gateway.complete(connection, files["SKILL.md"], case["input"])
            if connection is not gateway.active:
                return CHANGED
            results.append(bool(case["contains"]) and all(term in output for term in case["contains"]))
    except Exception:
        return "passed", "error", results, "Model request or response failed"
    if not results or not all(results):
        return "passed", "failed", results, "One or more evaluation cases failed"
    return "passed", "passed", results, ""


async def process(job):
    connection = gateway.active
    if job.status == "rejected":
        result = None
    else:
        async with asyncio.timeout(280):
            result = await check(job, connection)
    # Serialize final evidence with gateway changes, after all network calls.
    async with gateway.change_lock, engine.begin() as conn:
        if result and result[0] == "passed" and connection is not gateway.active:
            result = CHANGED
        await lock_skill(conn, job.slug)
        # Expired leases can be reclaimed. Only the current claimant can commit.
        row = (await query(conn, """
            DELETE FROM skill_jobs WHERE version_id=:vid AND lease=:lease RETURNING version_id
        """, vid=job.id, lease=job.lease)).first()
        if not row or not result:
            return
        scan, evaluation, results, reason = result
        summary = "Static scan blocked package" if scan == "failed" else reason
        await audit(conn, None, "skill.check", f"{job.id} {scan} {evaluation} {summary}",
                    skill=job.slug, version=job.version)
        if "error" in result and job.attempts < 3:
            await query(conn, """
                INSERT INTO skill_jobs (version_id, attempts, due)
                VALUES (:vid, :attempt, now()+interval '2 seconds')
            """, vid=job.id, attempt=job.attempts)
            return
        await query(conn, """
            UPDATE skill_versions SET scan=:scan, coverage=CAST(:coverage AS jsonb),
                evaluation=:evaluation, passed=:passed, case_results=:results, reason=:reason WHERE id=:vid
        """, scan=scan, coverage=json.dumps(job.manifest) if scan == "passed" else None,
                    evaluation=evaluation, passed=sum(results), results=results, reason=reason, vid=job.id)
        await activate(conn, job.slug, job.id)


async def run():
    while True:
        try:
            await purge()
            job = await claim()
            if job:
                await process(job)
                continue
        except Exception:
            logging.warning("Validation worker interrupted. Pending jobs will resume.")
        await asyncio.sleep(1)


async def purge():
    async with engine.begin() as conn:
        vid = (await query(conn, """
            UPDATE package_purges SET attempts=attempts+1, due=now()+interval '1 minute'
            WHERE version_id=(SELECT version_id FROM package_purges WHERE due<=now()
                ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING version_id
        """)).scalar()
    if vid:
        try:
            await asyncio.to_thread(storage.store.delete, vid)
        except Exception:
            logging.warning("Package purge deferred. Check storage permissions.")
            return
        async with engine.begin() as conn:
            await query(conn, "DELETE FROM package_purges WHERE version_id=:vid", vid=vid)
