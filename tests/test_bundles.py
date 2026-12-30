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

    def test_single_top_folder(self):
        # Skill packagers and folder compression store everything under one folder.
        files = {"SKILL.md": "Summary", "refs/a.txt": "one"}
        nested = [("meeting-summary/" + path, value) for path, value in files.items()]
        self.assertEqual(unpack(archive(nested)), files)
        self.assertEqual(unpack(archive([("meeting-summary/", ""), *nested])), files)

    def test_macos_metadata(self):
        files = {"SKILL.md": "Summary", "refs/a.txt": "one"}
        junk = [("__MACOSX/", ""), ("__MACOSX/demo/._SKILL.md", b"\x00\x05\x16\x07\xff"),
                ("__MACOSX/demo/refs/._a.txt", b"\x00")]
        for prefix in ("", "demo/"):
            with self.subTest(prefix=prefix):
                entries = [(prefix + path, value) for path, value in files.items()]
                entries += [(prefix + ".DS_Store", b"\x00Bud1\xff"),
                            (prefix + "refs/.DS_Store", b"\x00"), *junk]
                self.assertEqual(unpack(archive(entries)), files)
        # Ignored entries do not use up the file allowance.
        many = {"SKILL.md": "text", **{str(i): "" for i in range(63)}}
        forks = [("__MACOSX/._" + path, b"\x00") for path in many]
        self.assertEqual(unpack(archive([*many.items(), *forks])), many)

    def test_top_folder_layouts_rejected(self):
        for entries in (
            [("a/SKILL.md", "text"), ("b/notes", "")],
            [("a/SKILL.md", "text"), ("notes", "")],
            [("a/b/SKILL.md", "text")],
            [("a/readme", "text"), ("a/b/SKILL.md", "text")],
            [("a/SKILL.md", " ")],
            [("a/SKILL.md", "text"), ("A/notes", "")],
            [("__MACOSX/SKILL.md", "text")],
            [("a/SKILL.md", "text"), ("a/" + "/".join("abcdefgh"), "")],
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                unpack(archive(entries))

    def test_ignored_entries_are_still_checked(self):
        link = ZipInfo("__MACOSX/link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for entries in (
            [("__MACOSX/../a", "")], [("__MACOSX//a", "")], [("__MACOSX/./a", "")],
            [("../.DS_Store", "")], [("/.DS_Store", "")], [("__MACOSX/a\\b", "")],
            [(link, "SKILL.md")], [("__MACOSX/large", "x" * 262145)],
            [("__MACOSX/" + str(i), "x" * 262144) for i in range(4)],
            [("__MACOSX/" + str(i), "") for i in range(512)],
            [(".DS_Store", ""), (".ds_store", "")], [("__MACOSX/" + "a/" * 8 + "b", "")],
            [(".hidden", "")], [("refs/._a", "")], [(".DS_Store/a", "")],
        ):
            with self.subTest(first=entries[0][0]), self.assertRaises(ValueError):
                unpack(archive([("SKILL.md", "instructions"), *entries]))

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
