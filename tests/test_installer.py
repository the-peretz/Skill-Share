"""Fail closed before creating a prefix if a local wheel has changed."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class Installer(unittest.TestCase):
    def test_rejects_modified_wheel(self):
        script = Path(__file__).resolve().parents[1]/"scripts/install.sh"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rendered = root/"install.sh"
            rendered.write_text(script.read_text().replace("@SHA256@", "a"*64).replace("@VERSION@", "1.0.0"))
            wheel = root/"modified.whl"
            wheel.write_bytes(b"invalid")
            result = subprocess.run(["sh",rendered,root/"prefix",wheel],capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn(b"checksum",result.stderr)
            self.assertFalse((root/"prefix").exists())
