"""私有快照的恢复与拒绝覆盖测试。"""

import json
import sqlite3
import sys
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from catalog import ASSETS
from illustrations import TABLE as PAINT
from materials import SCHEMA as MATERIALS
from recording import SCHEMA as RECORDS
from recording import Dispatch, records
from runtime import TABLE
from snapshot import DB, EXAMPLE, LEDGER, MANIFEST, create, verify
from storage import Store
from studio import SCHEMA


class Snapshot(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "restore"
        self.key = "1" * 64
        with closing(Store(self.root / DB)) as store:
            store.conn.executescript(TABLE + ASSETS + SCHEMA)
            store.rows("INSERT INTO uploads VALUES(?,0)", ("upload/" + self.key,))
            store.rows("INSERT INTO projects VALUES('plan',1,0,0,'{}')")
        self.local = ["data/collection/" + self.key + suffix for suffix in (".webp", ".small.webp")]
        self.private = [
            *self.local,
            *sorted(EXAMPLE),
            LEDGER,
            "data/think/cache/" + self.key + ".json",
            "data/observe/restore-prompts.json",
        ]
        self.media = ["library/test/aa/aabbccdd.jpg", "data/observe/thumbs/test/aabbccdd.jpg"]
        for name in [
            *self.private,
            *self.media,
            "data/password.txt",
            "data/think/showcase/private.json",
            ".env",
            "data/think/dev/confidential.txt",
        ]:
            src = self.root / name
            src.parent.mkdir(exist_ok=True, parents=True)
            src.write_text(name)
        (self.root / "data/observe/library.json").write_text('{"test/aabbccdd":{}}')

    def test_roundtrip(self):
        for media in (False, True):
            file = create(self.root, include_media=media)
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            target = self.out / str(media)
            self.out.mkdir(exist_ok=True)
            names = self.private + (self.media if media else [])
            self.assertEqual(verify(file, restore=target), len(names) + 1)
            self.assertEqual(
                {str(p.relative_to(target)) for p in target.rglob("*") if p.is_file()}, set(names) | {DB}
            )
            for key in names:
                self.assertEqual((target / key).read_text(), key)
            with closing(sqlite3.connect(target / DB)) as db:
                self.assertEqual(db.execute("SELECT id FROM projects").fetchall(), [("plan",)])
            with self.assertRaises(ValueError):
                verify(file, restore=target)

    def test_private_material_and_finished_drawing_in_database(self):
        with closing(Store(self.root / DB)) as db:
            db.conn.executescript(MATERIALS + PAINT + RECORDS)
            db.rows(
                "INSERT INTO materials VALUES(?,?,?,?,?,?,?,?)",
                ("photo", "space", "digest", 1, 1, 0, b"private photo", b"thumb"),
            )
            db.rows("""INSERT INTO illustrations
                       (token,project,revision,source,number,parent,spec,state,phase,owner,created,updated)
                       VALUES('image','plan',1,'',0,'','{}','running','drawing','owner',0,0)""")
            with self.assertRaisesRegex(ValueError, "生图"):
                create(self.root)
            db.rows(
                "UPDATE illustrations SET state='done',phase='done',content=?,thumb=?",
                (b"private artwork", b"thumb"),
            )
            db.rows("INSERT INTO art_guides VALUES('image',1,?)", (b"private reference",))
            db.rows("INSERT INTO rendered_views VALUES('image',?)", (b"private review",))
            with Dispatch(
                db,
                "art",
                "image",
                {"id": "proof", "stage": "校对"},
                "proof",
                "成图校对",
                {"request": {"test": "原文"}},
            ) as d:
                d.finish({"check": "已收到"})
            verify(create(self.root), restore=self.out)
        with closing(Store(self.out / DB)) as restored:
            logged = records(restored, "art", "image")
            self.assertEqual(logged[0]["request"]["test"], "原文")
            self.assertEqual(logged[0]["response"]["check"], "已收到")
            self.assertEqual(restored.first("SELECT content FROM rendered_views")[0], b"private review")
            self.assertEqual(restored.first("SELECT content FROM art_guides")[0], b"private reference")
        with closing(sqlite3.connect(self.out / DB)) as saved:
            self.assertEqual(
                saved.execute("SELECT content FROM materials").fetchone()[0], b"private photo"
            )
            self.assertEqual(
                saved.execute("SELECT content FROM illustrations").fetchone()[0], b"private artwork"
            )

    def test_older_showcase_stays_private(self):
        previous = "data/think/showcase/case-2.zip"
        (self.root / previous).write_bytes(b"earlier example")
        fresh = create(self.root)
        old = self.root / "earlier.zip"
        with ZipFile(fresh) as src, ZipFile(old, "w") as dst:
            table = json.loads(src.read(MANIFEST))
            self.assertNotIn(previous, table)
            for key in table:
                dst.writestr(key, src.read(key))
            table[previous] = sha256(b"earlier example").hexdigest()
            dst.writestr(previous, b"earlier example")
            dst.writestr(MANIFEST, json.dumps(table))
        self.assertEqual(verify(old, restore=self.out), len(table))
        self.assertFalse((self.out / "data/think/showcase").exists())
        archived = self.out / "data/think/private/showcase"
        self.assertEqual((archived / "case-2.zip").read_bytes(), b"earlier example")
        self.assertTrue((archived / "case.json").is_file())
        self.assertTrue((self.out / DB).is_file())

    def test_reject_malformed(self):
        valid = create(self.root)
        for broken in (
            "../outside",
            "data/password.txt",
            "data/think/dev/private.json",
            "data/think/showcase/private.json",
            ".env",
            "images/unauthorized.png",
            LEDGER,
            self.local[0],
        ):
            with self.subTest(broken=broken):
                new = self.root / "malformed.zip"
                with ZipFile(valid) as src, ZipFile(new, "w") as dst:
                    table = json.loads(src.read(MANIFEST))
                    if broken == self.local[0]:
                        del table[broken]
                    elif broken != LEDGER:
                        table[broken] = sha256(b"abc").hexdigest()
                    for key in table:
                        dst.writestr(key, b"abc" if key == broken else src.read(key))
                    dst.writestr(MANIFEST, json.dumps(table))
                with self.assertRaises(ValueError):
                    verify(new, restore=self.out)
                self.assertFalse(self.out.exists())
                self.assertFalse((self.root / "outside").exists())

    def test_incomplete_or_linked_media(self):
        missing = self.root / self.media[0]
        missing.unlink()
        with self.assertRaises(ValueError):
            create(self.root, include_media=True)
        missing.symlink_to(self.root / ".env")
        with self.assertRaises(ValueError):
            create(self.root, include_media=True)
        (self.root / self.local[0]).unlink()
        with self.assertRaises(ValueError):
            create(self.root)


if __name__ == "__main__":
    unittest.main()
