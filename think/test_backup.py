"""真实 SQLite/WAL、隔离记录和模拟用量的恢复演练。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).parent))
import backup as b
from flow import Flow
from net import Net
from runtime import Runtime
from storage import Store
from test_think import fake, POSTS, ITEMS, LINKS

WRITE = fake({"D1": 2, "D2": 2, "D4": 2})
KEY = "0"*32


def demo(file):
    net = Net(data={"posts": POSTS, "items": ITEMS, "links": LINKS}, store=Store(file))
    return Runtime(Flow(net), writer=WRITE)


class PrivateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.home = self.temp / "app"
        self.state = self.home / b.STATE
        self.ledger = self.home / b.LEDGER
        self.dest = self.temp / "restored"
        self.rt = demo(self.state)
        self.addCleanup(self.rt.close)
        for key in (".env", "data/password.txt", "data/incoming/not-ours.zip", "data/think/cache/notes.json"):
            b.write(self.home / key, b"SECRET-DO-NOT-COPY")
        self.cache = self.home / b.CACHE / ("a"*64+".json")
        self.addCleanup(patch.stopall)
        patch.object(b.llm, "LEDGER", self.ledger).start()
        patch.object(b.llm, "CACHE", self.home / b.CACHE).start()
        patch.object(b.llm, "post", side_effect=AssertionError("不应产生任何外部调用")).start()

    def payments(self):
        b.llm.reserve("测试", "2"*24, .05)
        b.llm._append(step="测试", ok=True, ref="2"*24, uncertain=False, usd=.013)
        b.llm.reserve("中断", "3"*24, .08)
        b.llm.reserve("未知结果", "4"*24, .04)
        b.llm._append(step="未知结果", ok=False, ref="4"*24, uncertain=True)
        b.write(self.cache, b'{"answer":1}')

    def test_trial_store_and_votes_are_separate(self):
        from trial import TrialRuntime
        from test_trial import fixture
        rt = TrialRuntime(self.state,fixture)
        self.addCleanup(rt.close)
        self.assertEqual(rt.store.file, self.home / b.TRIAL)
        job=rt.start("试用钥匙海报",3,KEY,wait=True)
        self.assertEqual(job["state"],"done",job.get("error"))
        sid=job["session"]
        self.assertEqual(rt.select(sid,2)["preference"],"奇")
        self.assertFalse(rt.select(sid,2)["changed"])
        self.assertEqual(rt.select(sid,1)["preference"],"稳")
        self.assertEqual(rt.select(sid,1)["ratings"],{sid+"-1":True})
        with self.assertRaises(ValueError):
            rt.select(sid,False)
        archive,info=b.create(self.home)
        self.assertEqual(info["totals"]["trial"]["ideas"],3)
        self.assertEqual(info["totals"]["trial"]["votes"],1)
        self.assertEqual(info["totals"]["state"]["ideas"],0)
        self.assertEqual(info,b.verify(archive,self.dest,b.digest(archive)))
        other=TrialRuntime(self.dest / b.STATE,fixture)
        self.addCleanup(other.close)
        self.assertEqual(other.step(sid),rt.step(sid))
        self.assertEqual(other.select(sid,0)["ratings"],{})
        self.assertTrue(rt.step(sid)["ratings"])

    def test_real_restore_with_open_wal(self):
        result = self.rt.start("测试交稿", 3, KEY, wait=True)["result"]
        idea = result["ideas"][0]["编号"]
        self.rt.flow.feedback(idea, True)
        self.rt.flow.feedback(idea, False)
        opening = self.rt.guide("继续写", 1, "a"*32)
        draft = self.rt.sheet(opening["session"], stage="审题", answers=WRITE(opening["tasks"]))
        self.assertEqual(draft["stage"], "创意")
        self.rt.flow.net.override("D2-3", "停用·人工", "复核用")
        self.assertGreater(Path(str(self.state)+"-wal").stat().st_size, 0)
        file = self.home / b.VOTES
        file.parent.mkdir()
        with closing(sqlite3.connect(file)) as db, db:
            db.execute("CREATE TABLE votes (participant TEXT, trial TEXT, side TEXT, source TEXT)")
            db.execute("INSERT INTO votes VALUES (?,?,?,?)", ("a"*64, "t1", "b", "图片知识库"))
        self.payments()
        archive, info = b.create(self.home)
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(archive.parent.stat().st_mode & 0o777, 0o700)
        self.assertNotIn(b"SECRET-DO-NOT-COPY", archive.read_bytes())
        self.assertFalse(any(k.endswith(("-wal", "-shm")) for k in info["files"]))
        self.assertEqual(info["totals"]["budget"], b.llm.budget())
        self.assertEqual(info["totals"]["state"]["ideas"], 3)
        self.assertEqual(info["totals"]["state"]["votes"], 1)
        self.assertEqual(info["totals"]["image_votes"], 1)
        self.assertEqual(info["totals"]["budget"]["pending"], 2)
        self.assertEqual(info["totals"]["budget"]["reserved"], .12)
        # 原库继续修改不应改变老快照。
        self.rt.flow.feedback(idea, None)
        b.llm._append(step="中断", ok=True, ref="3"*24, uncertain=False, usd=.01)
        restored = b.verify(archive, self.dest, b.digest(archive))
        self.assertEqual(info, restored)
        for s in self.dest.rglob("*"):
            self.assertEqual(s.stat().st_mode & 0o077, 0)
        self.assertEqual(b.replay(self.dest / b.LEDGER), info["totals"]["budget"])
        self.assertEqual((self.dest / self.cache.relative_to(self.home)).read_bytes(), self.cache.read_bytes())
        other = demo(self.dest / b.STATE)
        self.addCleanup(other.close)
        self.assertFalse(other.step(result["session"])["ratings"][idea])
        self.assertEqual(other.flow.net.status("D2-3"), "停用·人工")
        self.assertEqual(other.sheet(draft["session"]), draft)
        for _ in range(3):
            draft = other.sheet(draft["session"], stage=draft["stage"], answers=WRITE(draft["tasks"]))
        self.assertTrue(draft["done"])
        self.assertFalse(self.rt.step(draft["session"])["done"])

    def test_files_and_missing_images(self):
        pics = self.home / "data/pictures.json"
        b.write(pics, b'[{"id":"cat1"}]')
        b.write(self.home / "images/cat1.jpg", b"photo")
        archive, info = b.create(self.home)
        self.assertEqual(info["totals"]["gallery_files"], 0)
        self.assertNotIn(b"photo", archive.read_bytes())
        with self.assertRaises(ValueError):
            b.create(self.home, gallery=True)
        b.write(self.home / "thumbs/cat1.jpg", b"thumbnail")
        b.write(self.home / "images/not-used.jpg", b"SECRET-DO-NOT-COPY")
        b.write(self.home / "data/observe/pairs.json", b'{"rows":[{"with":"a1","without":"a2"}]}')
        b.write(self.home / "data/observe/pictures/a1.jpg", b"first")
        b.write(self.home / "data/observe/pictures/a2.jpg", b"second")
        b.write(self.home / "data/observe/redrawn.json", b'{"demo":"a3"}')
        b.write(self.home / "data/observe/view/redraw/a3.jpg", b"third")
        b.write(self.home / "data/observe/restore-prompts.json", b'{"demo":"private"}')
        archive, info = b.create(self.home, gallery=True)
        self.assertEqual(info["totals"]["gallery_files"], 9)
        self.assertNotIn(b"SECRET-DO-NOT-COPY", archive.read_bytes())
        b.verify(archive, self.dest)
        self.assertEqual((self.dest/"images/cat1.jpg").read_bytes(), b"photo")
        self.assertEqual((self.dest/"data/observe/view/redraw/a3.jpg").read_bytes(), b"third")
        self.assertEqual((self.dest/"data/observe/restore-prompts.json").read_bytes(), b'{"demo":"private"}')

    def test_reject_target_and_digest(self):
        archive, _ = b.create(self.home)
        with self.assertRaisesRegex(ValueError, "整体摘要"):
            b.verify(archive, self.dest, "a"*64)
        self.assertFalse(self.dest.exists())
        self.dest.mkdir()
        b.write(self.dest/"keep", b"unchanged")
        with self.assertRaisesRegex(ValueError, "原目录未动"):
            b.verify(archive, self.dest)
        self.assertEqual((self.dest/"keep").read_bytes(), b"unchanged")
        self.assertEqual([x.name for x in self.dest.iterdir()], ["keep"])

    def test_reject_unexpected_changes(self):
        self.payments()
        archive, _ = b.create(self.home)
        with zipfile.ZipFile(archive) as z:
            contents = {name: z.read(name) for name in z.namelist()}
        for i, bad in enumerate(("../outside", ".env", b.STATE, b.LEDGER, b.DETAIL)):
            entries = contents.copy()
            if bad == b.DETAIL:
                obj = json.loads(entries[bad])
                obj["totals"]["budget"]["reserved"] = 0
                entries[bad] = json.dumps(obj).encode()
            else:
                entries[bad] = b"tampered"
            file = self.temp / f"bad-{i}.zip"
            with zipfile.ZipFile(file, "w") as z:
                for name, data in entries.items():
                    z.writestr(name, data)
            with self.assertRaises(ValueError):
                b.verify(file, self.dest)
            self.assertFalse(self.dest.exists())
        self.assertFalse((self.temp/"outside").exists())

    def test_refuse_active_job_or_ledger(self):
        with patch.object(self.rt, "dispatch"):
            self.rt.start("写到一半", 1, KEY)
        with self.assertRaisesRegex(ValueError, "自动写作"):
            b.create(self.home)
        self.rt.stop(KEY)
        for file in (self.ledger.with_suffix(".lock"), self.home / b.CACHE / "locks/a0"):
            with b.llm.lock(file), self.assertRaisesRegex(ValueError, "正在使用"):
                b.create(self.home)
        self.assertFalse(list((self.home/"data/think/private").glob("*")))
        b.create(self.home)

    def test_refuse_broken_or_missing_ledger(self):
        b.write(self.cache, b"{}")
        with self.assertRaisesRegex(ValueError, "没有账本"):
            b.create(self.home)
        b.write(self.ledger, b"{}")
        with self.assertRaisesRegex(ValueError, "渠道"):
            b.create(self.home)
        self.ledger.write_bytes(b"{")
        with self.assertRaisesRegex(ValueError, "JSON"):
            b.create(self.home)
        self.ledger.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "成功次数"):
            b.create(self.home)

    def test_refuse_aliases(self):
        self.ledger.symlink_to(self.home / ".env")
        with self.assertRaisesRegex(ValueError, "链接"):
            b.create(self.home)
        self.assertFalse(list((self.home/"data/think/private").glob("*")))


if __name__ == "__main__":
    unittest.main()
