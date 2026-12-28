"""网页代理和匿名实图投票。仅用临时数据，不读真实密码或发起任何外部请求。"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import thinking as w


class WebTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        a = patch.object(w, "TRIALS", self.path)
        a.start()
        self.addCleanup(a.stop)
        env = patch.dict(os.environ, {"THINK_VOTES": str(self.path / "votes.sqlite3")})
        env.start()
        self.addCleanup(env.stop)
        self.headers = {"X-Study": "b" * 32}
        self.arm = [{"source": kind, "picture": "画面-" + kind, "line": "文案-" + kind, "file": fn}
                    for kind, fn in [("知识库", "system.png"), ("其他", "baseline.jpg")]]
        self.sample = [{"id": "pair-1", "topic": "做一个封面", "ratio": "1:1", "entries": self.arm}]

    def make(self):
        (self.path / "manifest.json").write_text(json.dumps(self.sample))
        for a in self.arm:
            (self.path / a["file"]).write_bytes(a["source"].encode())

    def test_page_without_local_images(self):
        page = b"<html><body></body></html>"
        with patch.object(w, "ROOT", self.path), patch.object(w, "WEB", self.path), \
                patch.object(w.picture_library, "MEDIA", self.path / "study-assets"):
            flags = w.page_mode(page)
            for flag in (b'data-no-photos="1"', b'data-no-art="1"', b'data-no-comparison="1"'):
                self.assertIn(flag, flags)
            (self.path / "data/observe/thumbs").mkdir(parents=True)
            self.assertNotIn(b"data-no-photos", w.page_mode(page))
            self.assertIn(b"data-no-art", w.page_mode(page))
            for name in w.GUIDE_IMAGES.values():
                (self.path / name).parent.mkdir(exist_ok=True)
                (self.path / name).write_bytes(b"incorrect")
            self.assertNotIn(b"data-no-art", w.page_mode(page))
            self.assertIsNone(w.example_image("/think/examples/breakfast.png"))

    def test_route_allowlist(self):
        with patch.object(w.HTTP, "open", side_effect=AssertionError("不允许向后台发请求")):
            for route in ("open", "submit", "reload", "mcp", "abc?x=1", "../open", "health?x",
                          "http://example.com", "job/xx", "recent?offset=-5", "result/" + "0" * 34):
                self.assertEqual(w.forward(route)[0], 404)
                self.assertEqual(w.forward(route, {})[0], 404)
            self.assertEqual(w.forward("credit")[0], 404)
            self.assertEqual(w.forward("health", {})[0], 404)
        self.assertTrue(w.approved("https://study.example", "study.example"))
        self.assertFalse(w.approved("https://other.example", "study.example"))
        self.assertFalse(w.approved("null", "study.example"))

    def test_review_publication_only(self):
        report = w.learning()
        self.assertEqual(len(report["methods"]), 13)
        self.assertEqual(len(report["tests"]["rows"]), 32)
        for name in ("restore_prompt", "API97_", "password", "/home/", "session", "token"):
            self.assertNotIn(name, json.dumps(report))
        for m in report["methods"]:
            for ex in m["examples"]:
                self.assertIsInstance(ex["thumbnail"], bool)
                self.assertIsInstance(ex["full"], bool)
        with patch.object(w, "ROOT", self.path):
            self.assertEqual(w.learning(), {})
            folder = self.path / "data/think/learn/rounds"
            folder.mkdir(parents=True)
            file = folder / "catalog.json"
            file.write_text(json.dumps(report))
            self.assertFalse(w.learning()["methods"][0]["examples"][0]["full"])
            report["methods"][0]["examples"][0]["pic"] = "../secret"
            file.write_text(json.dumps(report))
            self.assertEqual(w.learning(), {})

    def test_exam_public_only(self):
        idea = {"picture": "茶杯", "truth": "刚出锅", "line": "", "elements": [], "look": [], "uid": "private"}
        vote = {"order": [[1, 0]], "best": None, "why": "一方缺交", "risk": "", "key": "private"}
        row = {"qid": "H01", "brief": "热茶", "sid": "private",
               "arms": {"system": {"ideas": []}, "general": {"ideas": [idea]}},
               "comparisons": {"general": {"winner": 1, "votes": [vote]}}}
        with patch.object(w, "EXAM", self.path):
            for qid in ["D01", "../F01", "F41", "F00", "H09", "H1", "H01?x=1", "H01/"]:
                self.assertEqual(w.exam(qid)[0], 404)
            self.assertEqual(w.exam("F01")[0], 503)
            file = self.path / "official.jsonl"
            file.write_text(json.dumps(row) + "\n")
            sha = hashlib.sha256(file.read_bytes()).hexdigest()
            (self.path / "index.json").write_text(json.dumps({"stages": {"official": {"sha256": sha}}}))
            self.assertEqual(w.exam("F01")[0], 404)
            status, data = w.exam("H01")
            self.assertEqual(status, 200)
            self.assertNotIn("private", json.dumps(data))
            self.assertEqual(data["arms"]["general"][0]["picture"], "茶杯")
            file.write_text(json.dumps(row))
            self.assertEqual(w.exam("H01")[0], 503)

    @unittest.skipUnless((w.EXAM / "index.json").is_file(), "等待正式档案")
    def test_each_exam(self):
        import arena
        rows = [json.loads(s) for s in (w.EXAM / "official.jsonl").read_text().splitlines()]
        self.assertEqual([r["qid"] for r in rows], list(arena.FINAL))
        for row in rows:
            status, record = w.exam(row["qid"])
            self.assertEqual(status, 200)
            self.assertEqual(record["topic"], row["brief"])
            for name, arm in row["arms"].items():
                self.assertEqual(record["arms"][name], list(map(arena.slim, arm["ideas"])))
            for name in row["comparisons"]:
                for a, b in zip(record["comparisons"][name]["votes"], row["comparisons"][name]["votes"], strict=True):
                    self.assertEqual(a["order"], b["order"])
                    self.assertEqual(a["why"], b["why"])
                    self.assertEqual(a.get("best"), b.get("best"))

    def test_blind_and_reveal(self):
        self.make()
        status, data = w.study(self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(set(data["rows"][0]), {"id", "topic", "ratio"})
        self.assertFalse(w.votes_file().exists())
        picture = w.picture("pair-1/a", self.headers["X-Study"])
        self.assertTrue(picture)
        self.assertNotEqual(picture, w.picture("pair-1/b", self.headers["X-Study"]))
        vote = {"id": "pair-1", "side": "a"}
        status, rows = w.study(self.headers, vote)
        self.assertEqual(status, 200)
        actual = rows["rows"][0]
        self.assertEqual(actual["vote"], "a")
        self.assertEqual(actual["a"]["source"], picture.read_text())
        self.assertNotIn("file", actual["a"])
        self.assertEqual(w.study(self.headers, {**vote, "side": "b"})[1]["rows"][0], actual)
        self.assertNotIn("vote", w.study({"X-Study": "e" * 32})[1]["rows"][0])

    def test_summary_is_independent_of_position(self):
        self.make()
        first = self.headers["X-Study"]
        ids = [c * 32 for c in "0123456789abcdef"]
        second = next(v for v in ids if w.variant("pair-1", v) != w.variant("pair-1", first))
        for viewer in (first, second):
            side = "b" if w.variant("pair-1", viewer) else "a"
            w.study({"X-Study": viewer}, {"id": "pair-1", "side": side})
        db = sqlite3.connect(w.votes_file())
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT side,source FROM votes ORDER BY side").fetchall(),
                         [("a", "知识库"), ("b", "知识库")])
        self.assertFalse(db.execute("SELECT 1 FROM votes WHERE participant=?", (first,)).fetchone())

    def test_partial_pairs_and_external_links_hidden(self):
        self.make()
        name = self.arm[1]["file"]
        (self.path / name).rename(self.path / "other.jpg")
        self.assertFalse(w.trials())
        (self.path / name).symlink_to(self.path / "other.jpg")
        self.assertFalse(w.trials())
        self.assertEqual(w.study(self.headers)[1], {"rows": []})
        self.assertIsNone(w.picture("pair-1/a", self.headers["X-Study"]))

    def test_visitor_and_file_constraints(self):
        self.assertEqual(w.study(self.headers), (200, {"rows": []}))
        self.make()
        self.assertEqual(w.study({"X-Study": "0"})[0], 400)
        for name in ("../../manifest", "pair-1/x", "pair-2/a", "pair-1/../b", "pair-1/system.png"):
            self.assertIsNone(w.picture(name, self.headers["X-Study"]))
        self.assertIsNone(w.picture("pair-1/a", ""))
        for data in ({"id": "404", "side": "a"}, {"id": "pair-1", "side": 1}, {}):
            self.assertEqual(w.study(self.headers, data)[0], 400)

    def test_first_concurrent_vote_is_preserved(self):
        self.make()
        def vote(side):
            return w.study(self.headers, {"id": "pair-1", "side": side})[1]["rows"][0]["vote"]
        with ThreadPoolExecutor(4) as pool:
            votes = list(pool.map(vote, list("ab" * 5)))
        self.assertEqual(len(set(votes)), 1)


if __name__ == "__main__":
    unittest.main()
