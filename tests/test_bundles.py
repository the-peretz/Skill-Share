"""Exercise in-memory bundle parsing without installing the API runtime."""
from io import BytesIO
import stat
import unittest
import warnings
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from backend.bundles import unpack


def archive(entries):
    data = BytesIO()
    with warnings.catch_warnings(), ZipFile(data, "w", compression=ZIP_DEFLATED) as bundle:
        warnings.simplefilter("ignore", UserWarning)
        for path, value in entries:
            bundle.writestr(path, value)
    return data.getvalue()


class BundleTests(unittest.TestCase):
    def test_download_round_trip(self):
        files = {"SKILL.md": "Summary 📅\n", "refs/a.txt": "one\r\ntwo"}
        self.assertEqual(unpack(archive(files.items())), files)
        self.assertEqual(unpack(archive([("refs/", ""), *files.items()])), files)

    def test_invalid_entries(self):
        link = ZipInfo("link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for entries in (
            [("../a", "")], [("bad/../", "")], [("a\\b", "")], [("/abs", "")],
            [("SKILL.md", "")], [("skill.md", "")], [("SKILL.md/a", "")],
            [("refs/a", ""), ("Refs/b", "")], [("a/", ""), ("a", "")],
            [(link, "SKILL.md")], [("binary", b"\xff")], [("nul", "\x00")],
            [("large", "x" * 262145)], [(str(i), "x" * 262144) for i in range(4)],
            [(str(i), "") for i in range(64)],
        ):
            with self.subTest(first=entries[0][0]), self.assertRaises(ValueError):
                unpack(archive([("SKILL.md", "instructions"), *entries]))

    def test_invalid_archive(self):
        body = bytearray(archive([("SKILL.md", "text")]))
        body[6] |= 1
        body[body.index(b"PK\x01\x02") + 8] |= 1
        for data in (body, b"not zip", archive([("readme", "text")]),
                     archive([("SKILL.md", " ")]), bytes(2 * 1024 * 1024 + 1)):
            with self.assertRaises(ValueError):
                unpack(data)
