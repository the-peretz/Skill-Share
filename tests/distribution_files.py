"""Run with python3 tests/distribution_files.py."""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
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
            npm = home / ".npmrc"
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
            npm.write_text("modified")
            with self.assertRaises(ValueError):
                setup("undo")
            npm.write_text(content)
            setup("undo")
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
            files = [home / ".claude.json", home / ".npmrc"]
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
