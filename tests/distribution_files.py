"""Run with python3 tests/distribution_files.py."""
import hashlib
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cli'))


def archive(files):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
    return {p: hashlib.sha256(d).hexdigest() for p, d in files.items()}, buffer.getvalue()


class Distribution(unittest.TestCase):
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

    def test_origin(self):
        from skill_share import origin
        for address in ("http://example.org", "https://u:p@example.org", "https://example.org/api",
                        "http://127.0.0.1:8000#other"):
            with self.assertRaises(ValueError):
                origin(address)
        self.assertEqual(origin("http://localhost:3000/"), "http://localhost:3000")


if __name__ == "__main__":
    unittest.main()
