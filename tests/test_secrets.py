import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.secret_files import secret


class SecretFiles(unittest.TestCase):
    def test_file_or_inline(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / "key"
            self.assertEqual(secret("KEY"), "")
            os.environ["KEY"] = "synthetic"
            self.assertEqual(secret("KEY"), "synthetic")
            os.environ["KEY_FILE"] = str(path)
            with self.assertRaises(ValueError):
                secret("KEY")
            os.environ["KEY"] = ""
            with self.assertRaises(ValueError):
                secret("KEY")
            for value in ("", "   ", "line\ntwo"):
                path.write_text(value)
                with self.assertRaises(ValueError):
                    secret("KEY")
            path.write_text("fixture\n")
            self.assertEqual(secret("KEY"), "fixture")
