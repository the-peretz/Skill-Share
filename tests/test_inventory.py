import unittest
from scripts.inventory import classify, inventory


class InventoryTest(unittest.TestCase):
    def test_boundary(self):
        for path in ("cli/dist/package.zip", "docs/private.md", "portal/public/logo.svg", ".env"):
            self.assertEqual(classify("100644", path), "exclude")
        self.assertEqual(classify("120000", "backend/app/link.py"), "exclude")
        self.assertEqual(classify("160000", "backend/app/module.py"), "exclude")
        self.assertEqual(classify("100644", "portal/tests/card.tsx"), "review")
        self.assertEqual(classify("100644", "cli/pyproject.toml"), "replace")

    def test_snapshot(self):
        result = inventory(".", "HEAD")
        self.assertIn(".gitignore", [f["path"] for f in result["files"]])
        self.assertTrue(all(f["blob"] for f in result["files"]))
