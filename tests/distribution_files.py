"""Run with python3 tests/distribution_files.py."""
from contextlib import contextmanager, redirect_stderr
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

CLI = Path(__file__).resolve().parents[1] / 'cli'
sys.path.insert(0, str(CLI))


def archive(files):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
    return {p: hashlib.sha256(d).hexdigest() for p, d in files.items()}, buffer.getvalue()


@contextmanager
def serve(routes):
    """A loopback HTTP server which records each request line."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.command + " " + self.path)
            body = routes.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        do_PUT = do_DELETE = do_GET

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", seen
        finally:
            server.shutdown()


def release(slug, text=b"ok"):
    """Routes serving one released skill."""
    hashes, data = archive({"SKILL.md": text})
    return {f"/api/installs/{slug}": b'{"ok":true}',
            f"/api/registry/{slug}/manifest": json.dumps({"slug": slug, "files": hashes}).encode(),
            f"/api/skills/{slug}/download": data}


def installed(home, slug, text="ok", **receipt):
    """A copy recorded by an earlier install, by default for another deployment."""
    target = home / ".agents/skills" / slug
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text(text)
    state = home / ".skill-share"
    state.mkdir(mode=0o700, exist_ok=True)
    record = state / (slug + ".receipt.json")
    record.write_text(json.dumps({"slug": slug, "files": {"SKILL.md": hashlib.sha256(b"ok").hexdigest()},
                                  "origin": "https://old.example.org", "user": "me", **receipt}))
    return target, record


def command(home, origin, *args, **env):
    """Run the installed command with a disposable home and a saved session."""
    session = home / ".skill-share/session.json"
    session.parent.mkdir(mode=0o700, exist_ok=True)
    session.write_text(json.dumps({"origin": origin, "token": "sample-token", "user": "me"}))
    session.chmod(0o600)
    clean = {k: v for k, v in os.environ.items()
             if not k.lower().endswith("_proxy") and k != "SKILL_SHARE_ORIGIN"}
    return subprocess.run([sys.executable, "-B", str(CLI / "skill_share.py"), *args],
                          env={**clean, "HOME": str(home), **env},
                          capture_output=True, text=True, timeout=30)


def left_paths(result):
    return [item["path"] for item in result["left"]]


def applied_by_040(home, address="https://old.example.org"):
    """Files and journal exactly as release 0.4.0 left them."""
    host = address.split(":", 1)[1]
    before = {0: '{"theme":"dark"}', 1: "color=true\n"}
    after = {0: json.dumps({"theme": "dark", "mcpServers": {"skill-share": {
                 "type": "http", "url": address + "/mcp"}}}, indent=2) + "\n",
             1: before[1] + f"@skill-share:registry={address}/api/registry/\n"
                f"{host}/api/registry/:_authToken=${{SKILL_SHARE_NPM_TOKEN}}\n"}
    for index, name in enumerate((".claude.json", ".npmrc")):
        (home / name).write_text(after[index])
    (home / ".skill-share").mkdir(mode=0o700, exist_ok=True)
    (home / ".skill-share/clients-backup.json").write_text(json.dumps(
        [(i, before[i], hashlib.sha256(after[i].encode()).hexdigest()) for i in before]))


class SubscriptionClient:
    address = "https://skills.example.org"

    def __init__(self):
        self.routes = release("demo", b"new")
        self.mutations = []
        self.on_request = None

    def request(self, path, method="GET", binary=False):
        if method == "GET":
            data = self.routes["/api/" + path]
            return data if binary else json.loads(data)
        self.mutations.append((method, path))
        if self.on_request:
            self.on_request()
        return {"ok": True}


class SubscriptionRollback(unittest.TestCase):
    def setUp(self):
        import skill_share as cli
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        roots = patch.multiple(cli, HOME=self.home / ".skill-share",
                               SKILLS=self.home / ".agents/skills")
        roots.start()
        self.addCleanup(roots.stop)
        cli.HOME.mkdir()
        self.file = cli.SKILLS / "demo/SKILL.md"
        self.receipt = cli.HOME / "demo.receipt.json"
        self.client = SubscriptionClient()
        self.update = cli.update

    def previous_install(self):
        installed(self.home, "demo", origin=self.client.address)
        self.original = self.receipt.read_bytes()

    def assert_restored(self):
        self.assertEqual(self.file.read_bytes(), b"ok")
        self.assertEqual(self.receipt.read_bytes(), self.original)

    def test_save_failure_skips_put(self):
        self.previous_install()
        original = self.receipt.lstat()
        with patch("skill_share.save", side_effect=OSError("full")), self.assertRaisesRegex(OSError, "full"):
            self.update(self.client, "me", "demo", "install")
        self.assertEqual(self.client.mutations, [])
        self.assert_restored()
        self.assertTrue(os.path.samestat(original, self.receipt.lstat()))

    def test_failure_after_receipt_replacement_restores_original(self):
        from skill_share import save
        self.previous_install()

        def late_failure(path, value):
            save(path, value)
            raise OSError("close failed")

        with patch("skill_share.save", late_failure), self.assertRaisesRegex(OSError, "close failed"):
            self.update(self.client, "me", "demo", "install")
        self.assertEqual(self.client.mutations, [])
        self.assert_restored()

    def test_save_failure_can_restore_without_allocating_a_directory(self):
        self.previous_install()

        def full_disk(*args):
            no_space = patch("tempfile.mkdtemp", side_effect=OSError("no more directories"))
            no_space.start()
            self.addCleanup(no_space.stop)
            raise OSError("receipt write failed")

        with patch("skill_share.save", full_disk), self.assertRaisesRegex(OSError, "receipt write failed"):
            self.update(self.client, "me", "demo", "install")
        self.assertEqual(self.client.mutations, [])
        self.assert_restored()

    def test_unlink_failure_skips_delete(self):
        self.previous_install()
        with patch.object(Path, "unlink", side_effect=OSError("busy")), self.assertRaisesRegex(OSError, "busy"):
            self.update(self.client, "me", "demo", "uninstall")
        self.assertEqual(self.client.mutations, [])
        self.assert_restored()

    def reject(self, action, edit=False):
        def check_local_commit():
            if action == "install":
                self.assertTrue(self.file.exists())
                self.assertEqual(self.file.read_bytes(), b"new")
                manifest = json.loads(self.client.routes["/api/registry/demo/manifest"])
                self.assertEqual(json.loads(self.receipt.read_text())["files"], manifest["files"])
                if edit:
                    self.file.write_bytes(b"my changes")
            else:
                self.assertFalse(self.file.parent.exists())
                self.assertFalse(self.receipt.exists())

                if edit:
                    self.file.parent.mkdir()
                    self.file.write_bytes(b"my changes")
            raise RuntimeError("Rejected")

        self.client.on_request = check_local_commit
        with self.assertRaisesRegex(RuntimeError, "Rejected"):
            self.update(self.client, "me", "demo", action)
        method = "PUT" if action == "install" else "DELETE"
        self.assertEqual(self.client.mutations, [(method, "installs/demo")])

    def test_rejected_install(self):
        self.reject("install")
        self.assertFalse(self.file.parent.exists())
        self.assertFalse(self.receipt.exists())

    def test_rejected_install_restores_orphan_receipt(self):
        self.receipt.write_bytes(b"unreadable JSON")
        self.reject("install")
        self.assertFalse(self.file.parent.exists())
        self.assertEqual(self.receipt.read_bytes(), b"unreadable JSON")

    def test_rejected_upgrade(self):
        self.previous_install()
        self.reject("install")
        self.assert_restored()

    def test_rejected_uninstall(self):
        self.previous_install()
        self.reject("uninstall")
        self.assert_restored()

    def test_failed_receipt_restore_keeps_backup_and_reports_path(self):
        self.previous_install()

        def reject_delete():
            self.assertFalse(self.receipt.exists())
            raise RuntimeError("Rejected")

        self.client.on_request = reject_delete
        with (patch.object(Path, "replace", side_effect=OSError("restore failed")),
              redirect_stderr(StringIO()) as warning,
              self.assertRaisesRegex(OSError, "restore failed")):
            self.update(self.client, "me", "demo", "uninstall")
        self.assertEqual(self.client.mutations, [("DELETE", "installs/demo")])
        self.assertEqual(self.file.read_bytes(), b"ok")
        backups = list(self.receipt.parent.glob("*/demo.receipt.json"))
        self.assertEqual([p.read_bytes() for p in backups], [self.original])
        self.assertIn(str(backups[0]), warning.getvalue())

    def assert_preserved(self, warning):
        copies = list(self.home.glob(".agents/.skill-share-backup-*/demo/SKILL.md"))
        self.assertEqual([p.read_bytes() for p in copies], [b"my changes"])
        self.assertIn(str(copies[0].parents[1]), warning.getvalue())

    def test_rejected_upgrade_preserves_pending_edits(self):
        self.previous_install()
        with redirect_stderr(StringIO()) as warning:
            self.reject("install", edit=True)
        self.assert_restored()
        self.assert_preserved(warning)

    def test_rejected_uninstall_preserves_recreated_directory(self):
        self.previous_install()
        with redirect_stderr(StringIO()) as warning:
            self.reject("uninstall", edit=True)
        self.assert_restored()
        self.assert_preserved(warning)

    def test_successful_upgrade_preserves_edits_to_open_file(self):
        self.previous_install()
        with self.file.open("r+b", buffering=0) as stream, redirect_stderr(StringIO()) as warning:
            self.client.on_request = lambda: stream.write(b"my changes")
            self.update(self.client, "me", "demo", "install")
        self.assertEqual(self.file.read_bytes(), b"new")
        self.assert_preserved(warning)


class Distribution(unittest.TestCase):
    def test_receipt_without_directory_is_ignored(self):
        for action in ("install", "uninstall"):
            with tempfile.TemporaryDirectory() as work, serve(release("demo")) as (origin, seen):
                home = Path(work)
                target, receipt = installed(home, "demo", user="other")
                (target / "SKILL.md").unlink()
                target.rmdir()
                run = command(home, origin, action, "demo")
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(target.exists(), action == "install")
                self.assertEqual(receipt.exists(), action == "install")
                if action == "install":
                    self.assertEqual(json.loads(receipt.read_text())["origin"], origin)

    def test_copy_from_another_account(self):
        for owner in ({"user": "other"}, {"origin": "https://old.example.org"}):
            with tempfile.TemporaryDirectory() as work, serve(release("demo")) as (origin, seen):
                home = Path(work)
                target, receipt = installed(home, "demo", **{"origin": origin, **owner})
                run = command(home, origin, "install", "demo")
                self.assertEqual(run.returncode, 1)
                for text in (str(target), str(receipt), "skill-share uninstall demo", "move"):
                    self.assertIn(text, run.stderr)
                (target / "SKILL.md").write_text("mine")
                run = command(home, origin, "uninstall", "demo")
                self.assertEqual(run.returncode, 1)
                self.assertIn(str(receipt), run.stderr)
                self.assertEqual((target / "SKILL.md").read_text(), "mine")
                (target / "SKILL.md").write_text("ok")
                run = command(home, origin, "uninstall", "demo")
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertFalse(target.exists() or receipt.exists())
                self.assertEqual(seen, [])  # Nothing to unsubscribe for this account.

    def test_sync_continues_past_a_failure(self):
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            routes = {**release("first"), **release("second"),
                      "/api/installs": b'[{"slug":"first"},{"slug":"second"}]'}
            with serve(routes) as (origin, _):
                target, _ = installed(home, "first", "mine", origin=origin)
                run = command(home, origin, "sync")
            self.assertEqual(run.returncode, 1, run.stderr)
            first, second = json.loads(run.stdout)
            self.assertEqual((first["slug"], first["ok"]), ("first", False))
            self.assertIn(str(target), first["error"])
            self.assertEqual(second["slug"], "second")
            self.assertEqual((home / ".agents/skills/second/SKILL.md").read_text(), "ok")
            self.assertEqual((target / "SKILL.md").read_text(), "mine")


    def test_sync_continues_past_a_corrupt_archive(self):
        routes = {**release("first", b"hello world " * 50), **release("second"),
                  "/api/installs": b'[{"slug":"first"},{"slug":"second"}]'}
        data = bytearray(routes["/api/skills/first/download"])
        start = 30 + len("SKILL.md")  # The deflate stream follows the local file header.
        data[start:start + 2] = b"\xff\xff"
        routes["/api/skills/first/download"] = bytes(data)
        with tempfile.TemporaryDirectory() as work, serve(routes) as (origin, _):
            home = Path(work)
            run = command(home, origin, "sync")
            self.assertEqual(run.returncode, 1, run.stderr)
            first, second = json.loads(run.stdout)
            self.assertEqual((first["slug"], first["ok"]), ("first", False))
            self.assertEqual(second["slug"], "second")
            self.assertEqual((home / ".agents/skills/second/SKILL.md").read_text(), "ok")
            self.assertFalse((home / ".agents/skills/first").exists())

    def test_files(self):
        from skill_share import unpack
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d)
            hashes, data = archive({"SKILL.md": b"ok"})
            unpack(dest, hashes, data)
            self.assertEqual((dest / "SKILL.md").read_bytes(), b"ok")

    def test_corruption(self):
        from skill_share import unpack
        for extra in ({"../escape": b"x"}, {"a": b"x", "A": b"x"}, {"foo": b"x"*262145},
                      {"test\\foo": b"x"}, {"skill.md": b"x"}, {"NUL.txt": b"x"}):
            with tempfile.TemporaryDirectory() as d:
                hashes, data = archive({"SKILL.md": b"ok", **extra})
                with self.assertRaises(ValueError):
                    unpack(Path(d), hashes, data)
        hashes, data = archive({"SKILL.md": b"ok"})
        hashes["SKILL.md"] = "0"*64
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            unpack(Path(d), hashes, data)

    def test_client_configuration(self):
        import json
        import skill_share as cli
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            (home / ".claude").mkdir()
            config = home / ".claude/settings.json"
            config.write_text('{"theme":"dark"}')
            npm = home / ".skill-share/npmrc"
            npm.parent.mkdir(mode=0o700)
            npm.write_text("color=true\n")
            def setup(mode):
                return cli.configure_clients(home, "https://skills.example.org", mode, "example/market")
            self.assertEqual(len(setup("preview")["changes"]), 3)
            self.assertFalse((home / ".claude.json").exists())
            setup("apply")
            self.assertEqual(setup("apply")["changes"], [])
            self.assertEqual(json.loads(config.read_text())["theme"], "dark")
            self.assertIn("SKILL_SHARE_NPM_TOKEN", npm.read_text())
            self.assertEqual(json.loads((home / ".claude.json").read_text())["mcpServers"]["skill-share"]["url"],
                             "https://skills.example.org/mcp")
            content = npm.read_text()
            npm.write_text(content.replace("example.org", "example.net"))
            self.assertEqual(left_paths(setup("undo")), [str(npm)])
            self.assertIn("example.net", npm.read_text())
            npm.write_text(content)
            self.assertEqual(setup("undo")["left"], [])
            self.assertEqual(npm.read_text(), "color=true\n")
            self.assertEqual(config.read_text(), '{"theme":"dark"}')
            self.assertFalse((home / ".claude.json").exists())
            npm.unlink()
            npm.symlink_to(config)
            with self.assertRaises(ValueError):
                setup("apply")

    def test_registered_client_and_large_backup(self):
        import json
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            files = [home / ".claude.json", home / ".skill-share/npmrc"]
            files[1].parent.mkdir(mode=0o700)
            original = ['{"value":"' + 'x'*600000 + '"}', '#' + 'x'*600000]
            for path, data in zip(files, original):
                path.write_text(data)
            args = (home, "https://skills.example.org", "apply")
            with self.assertRaises(ValueError):
                configure_clients(*args, client_id="demo")
            configure_clients(*args, client_id="demo", callback_port=8123)
            entry = json.loads(files[0].read_text())["mcpServers"]["skill-share"]
            self.assertEqual(entry["oauth"], {"clientId":"demo", "callbackPort":8123})
            configure_clients(home, "", "undo")
            self.assertEqual([path.read_text() for path in files], original)

    def test_undo_keeps_other_changes(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            claude, npm = home / ".claude.json", home / ".skill-share/npmrc"
            settings = home / ".claude/settings.json"
            npm.parent.mkdir(mode=0o700)
            npm.write_text("color=true")
            npm.chmod(0o640)
            def setup(mode, address="https://skills.example.org"):
                return configure_clients(home, address, mode, "example/market")
            setup("apply")
            self.assertEqual(npm.stat().st_mode & 0o777, 0o640)
            # Claude Code saves its own state, and npm gains an unrelated line.
            data = json.loads(claude.read_text())
            data["projects"] = {"demo": {}}
            data["mcpServers"]["other"] = {"type": "http"}
            claude.write_text(json.dumps(data))
            npm.write_text(npm.read_text() + "audit=false\n")
            result = setup("undo")
            self.assertEqual((len(result["restored"]), result["left"]), (3, []))
            self.assertEqual(json.loads(claude.read_text()),
                             {"mcpServers": {"other": {"type": "http"}}, "projects": {"demo": {}}})
            self.assertEqual(npm.read_text(), "color=true\naudit=false\n")
            self.assertEqual(npm.stat().st_mode & 0o777, 0o640)
            self.assertFalse(settings.exists())

    def test_undo_reports_an_edited_entry(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            claude, npm = home / ".claude.json", home / ".skill-share/npmrc"
            def setup(mode):
                return configure_clients(home, "https://skills.example.org", mode)
            setup("apply")
            data = json.loads(claude.read_text())
            data["mcpServers"]["skill-share"]["url"] = "https://mine.example.org/mcp"
            claude.write_text(json.dumps(data))
            run = command(home, "https://skills.example.org", "configure", "--undo")
            self.assertEqual(run.returncode, 1, run.stderr)
            (left,) = json.loads(run.stdout)["left"]
            self.assertEqual(left["path"], str(claude))
            self.assertIn("entry was changed", left["reason"])
            self.assertEqual(json.loads(claude.read_text()), data)
            self.assertFalse(npm.exists())
            with self.assertRaises(ValueError):
                setup("apply")
            del data["mcpServers"]["skill-share"]
            claude.write_text(json.dumps(data))
            self.assertEqual(setup("undo")["left"], [])
            with self.assertRaises(ValueError):
                setup("undo")

    def test_large_claude_state(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            claude = home / ".claude.json"
            # Larger than the other files may be, and longer still once escaped in the journal.
            claude.write_text(json.dumps({"history": "\u00e9" * 2**21}, ensure_ascii=False))
            configure_clients(home, "https://skills.example.org", "apply")
            data = json.loads(claude.read_text())
            data["projects"] = "x" * 2**21
            claude.write_text(json.dumps(data))
            self.assertEqual(configure_clients(home, "", "undo")["left"], [])
            del data["mcpServers"]
            self.assertEqual(json.loads(claude.read_text()), data)
            claude.write_text(" " * 2**24 + "{}")
            with self.assertRaises(ValueError):
                configure_clients(home, "https://skills.example.org", "apply")

    def test_own_line_using_the_token_variable(self):
        from skill_share import configure_clients
        own = "//other.example.org/:_authToken=${SKILL_SHARE_NPM_TOKEN}\n"
        for mode in ("undo", "apply"):
            with tempfile.TemporaryDirectory() as work:
                home = Path(work)
                npm = home / ".npmrc"
                applied_by_040(home)
                npm.write_text(npm.read_text() + own)
                result = configure_clients(home, "https://old.example.org", mode)
                self.assertEqual(result.get("left", []), [])
                self.assertEqual(npm.read_text(), "color=true\n" + own)

    def test_undo_after_apply_stops_on_an_edited_entry(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            claude, npm = home / ".claude.json", home / ".npmrc"
            applied_by_040(home)
            data = json.loads(claude.read_text())
            data["mcpServers"]["skill-share"]["url"] = "https://mine.example.org/mcp"
            claude.write_text(json.dumps(data))
            lines = npm.read_text()
            with self.assertRaises(ValueError):
                configure_clients(home, "https://new.example.org", "apply")
            self.assertEqual(npm.read_text(), lines)
            self.assertEqual(left_paths(configure_clients(home, "", "undo")), [str(claude)])
            self.assertEqual(npm.read_text(), "color=true\n")

    def test_apply_for_a_new_origin(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            claude, npm = home / ".claude.json", home / ".skill-share/npmrc"
            npm.parent.mkdir(mode=0o700)
            npm.write_text("color=true\n")
            configure_clients(home, "https://old.example.org", "apply")
            data = json.loads(claude.read_text())
            data["projects"] = {}
            claude.write_text(json.dumps(data))
            configure_clients(home, "https://new.example.org", "apply")
            self.assertEqual(json.loads(claude.read_text())["mcpServers"]["skill-share"]["url"],
                             "https://new.example.org/mcp")
            self.assertNotIn("old.example.org", npm.read_text())
            self.assertIn("//new.example.org/api/registry/", npm.read_text())
            self.assertEqual(configure_clients(home, "", "undo")["left"], [])
            self.assertEqual(json.loads(claude.read_text()), {"projects": {}})
            self.assertEqual(npm.read_text(), "color=true\n")

    def test_earlier_journal_format(self):
        from skill_share import configure_clients
        for mode in ("undo", "apply"):
            with tempfile.TemporaryDirectory() as work:
                home = Path(work)
                claude, npm = home / ".claude.json", home / ".npmrc"
                applied_by_040(home)
                data = json.loads(claude.read_text())
                data["projects"] = {}
                claude.write_text(json.dumps(data))
                if mode == "apply":
                    configure_clients(home, "https://new.example.org", "apply")
                    self.assertEqual(json.loads(claude.read_text())["mcpServers"]["skill-share"]["url"],
                                     "https://new.example.org/mcp")
                self.assertEqual(configure_clients(home, "", "undo")["left"], [])
                self.assertEqual(json.loads(claude.read_text()), {"theme": "dark", "projects": {}})
                self.assertEqual(npm.read_text(), "color=true\n")
                self.assertFalse((home / ".skill-share/npmrc").exists())

    def test_npm_lines_stay_out_of_the_user_npmrc(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            configure_clients(home, "https://skills.example.org", "apply")
            self.assertFalse((home / ".npmrc").exists())
            private = home / ".skill-share/npmrc"
            self.assertIn("SKILL_SHARE_NPM_TOKEN", private.read_text())
            self.assertEqual(private.stat().st_mode & 0o777, 0o600)

    def test_apply_moves_earlier_npm_lines(self):
        from skill_share import configure_clients
        address = "https://old.example.org"
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            npm, private = home / ".npmrc", home / ".skill-share/npmrc"
            applied_by_040(home)
            expected = [str(npm), str(private)]
            self.assertEqual(configure_clients(home, address, "preview")["changes"], expected)
            self.assertIn("SKILL_SHARE_NPM_TOKEN", npm.read_text())
            self.assertEqual(configure_clients(home, address, "apply")["changes"], expected)
            self.assertEqual(npm.read_text(), "color=true\n")
            self.assertIn(address, private.read_text())
            # Lines the user adds back afterwards are theirs.
            npm.write_text(private.read_text())
            self.assertEqual(configure_clients(home, address, "apply")["changes"], [])
            self.assertEqual(configure_clients(home, "", "undo")["left"], [])
            self.assertIn(address, npm.read_text())
            self.assertFalse(private.exists())

    def test_apply_reports_edited_earlier_npm_lines(self):
        from skill_share import configure_clients
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            npm = home / ".npmrc"
            applied_by_040(home)
            edited = npm.read_text().replace("${SKILL_SHARE_NPM_TOKEN}", "mine")
            npm.write_text(edited)
            run = command(home, "https://old.example.org", "--origin", "https://old.example.org",
                          "configure", "--apply")
            self.assertEqual(run.returncode, 0, run.stderr)
            (left,) = json.loads(run.stdout)["left"]
            self.assertEqual(left["path"], str(npm))
            self.assertIn("npm lines were changed", left["reason"])
            self.assertEqual(npm.read_text(), edited)
            self.assertEqual(left_paths(configure_clients(home, "", "undo")), [str(npm)])

    def test_loopback_ignores_proxy(self):
        with tempfile.TemporaryDirectory() as work:
            with serve({"/api/me": b'{"id":"me"}'}) as (origin, direct), serve({}) as (proxy, proxied):
                run = command(Path(work), origin, "whoami", http_proxy=proxy)
            self.assertEqual(proxied, [])
            self.assertEqual(direct, ["GET /api/me"])
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_remote_origin_keeps_proxy(self):
        from unittest import mock
        from skill_share import Client
        from urllib.request import ProxyHandler
        with mock.patch.dict(os.environ, {"https_proxy": "http://127.0.0.1:9"}):
            handlers = Client("https://skills.example.org").http.handlers
        self.assertEqual([h.proxies["https"] for h in handlers if isinstance(h, ProxyHandler)],
                         ["http://127.0.0.1:9"])

    def test_origin(self):
        from skill_share import origin
        for address in ("http://example.org", "https://u:p@example.org", "https://example.org/api",
                        "http://127.0.0.1:8000#other"):
            with self.assertRaises(ValueError):
                origin(address)
        self.assertEqual(origin("http://localhost:3000/"), "http://localhost:3000")


if __name__ == "__main__":
    unittest.main()
