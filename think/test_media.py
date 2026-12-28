"""迁移只允许仓库清单中的文件，重复执行不改写已存在的内容。"""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).parent))
import media


class TransferTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.source, self.target, self.archive = folder / "src", folder / "dest", folder / "pics.zip"
        (self.source / "public").mkdir(parents=True)
        self.rows = {}
        for name, kind in [("sample.jpg", "methods"), ("more.jpg", "library"), ("render.png", "showcase")]:
            data = name.encode()
            fn = "public/" + name
            (self.source / fn).write_bytes(data)
            self.rows[fn] = [kind, len(data), media.digest(data)]
        (self.source / ".env").write_text("hidden")

    def test_repeatable(self):
        media.pack(self.source, self.rows, self.archive)
        self.assertEqual(self.archive.stat().st_mode & 0o077, 0)
        with zipfile.ZipFile(self.archive) as f:
            self.assertEqual(set(f.namelist()), set(self.rows))
        self.assertEqual(media.transfer(self.archive, self.rows, self.target), 3)
        self.assertEqual(media.transfer(self.archive, self.rows, self.target), 0)
        self.assertEqual(media.scan(self.target, self.rows)["changed"], 0)
        self.assertFalse((self.target / ".env").exists())
        with self.assertRaisesRegex(ValueError, "已存在"):
            media.pack(self.source, self.rows, self.archive)

    def test_check_first(self):
        media.pack(self.source, self.rows, self.archive)
        (self.target / "public").mkdir(parents=True)
        dest = self.target / "public/sample.jpg"
        dest.write_text("already here")
        with self.assertRaisesRegex(ValueError, "不同内容"):
            media.transfer(self.archive, self.rows, self.target)
        self.assertEqual(dest.read_text(), "already here")
        self.assertFalse((self.target / "public/more.jpg").exists())
        self.assertEqual(media.scan(self.target, self.rows)["changed"], 1)
        self.assertEqual(media.scan(self.target, self.rows)["missing"], 2)

    def test_unauthorized(self):
        for relative in ("../escape", "/file", "a/./c", "root//file", "x\\data"):
            with self.assertRaises(ValueError):
                media.path_at(self.target, relative)
        self.target.mkdir()
        (self.target / "public").symlink_to(self.source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "链接"):
            media.path_at(self.target, "public/more.jpg")
        media.pack(self.source, self.rows, self.archive)
        with zipfile.ZipFile(self.archive, "a") as z:
            z.writestr("public/session.json", "bad")
        with self.assertRaisesRegex(ValueError, "文件与指定范围"):
            media.transfer(self.archive, self.rows)

    def test_detect_wrong_content(self):
        with zipfile.ZipFile(self.archive, "w") as z:
            for name, fields in self.rows.items():
                z.writestr(name, b"x" * fields[1])
        with self.assertRaisesRegex(ValueError, "媒体摘要"):
            media.transfer(self.archive, self.rows, self.target)
        self.assertFalse(self.target.exists())

    def test_scopes_match_tracked_knowledge(self):
        rows = media.checked_index()
        self.assertEqual(len(media.select(rows, "showcase")), 14)
        self.assertEqual(len(media.select(rows, "library")), 2 * 2127)
        self.assertEqual(len(media.select(rows, "methods")), 2 * 242)
        web = media.select(rows, "web")
        self.assertEqual(len(web), 105)
        self.assertEqual({name: attrs[2] for name, attrs in web.items()}, media.web_media())
        legacy = media.select(rows, "legacy")
        self.assertEqual(len(legacy), 4268)
        self.assertFalse(set(legacy).intersection(web))
        self.assertEqual(legacy | web, rows)
        self.assertEqual(len(media.select(rows, "all")), len(rows))
        self.assertFalse(any(p.endswith((".sqlite3", ".env", "password.txt")) for p in rows))


if __name__ == "__main__":
    unittest.main()
