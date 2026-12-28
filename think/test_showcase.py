"""成图对照只使用虚构稿件和替身，不向渠道或图片工具发送测试请求。"""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import showcase


def proposal(side):
    info = [{"design": "一张凳子", "why": "不传给生图工具的理由"}]
    return {"picture": "海边散步" + side, "truth": "天气晴", "line": "走吧", "elements": info, "look": info,
            "path": "/private/gallery.png", "role": "D1", "score": 42}


class ShowcaseTest(unittest.TestCase):
    def setUp(self):
        self.data = {"version": "123", "brief": "户外旅行", "arms": {
            side: {"ideas": [proposal(s + i) for i in "123"]} for side, s in zip(showcase.TEAMS, ("缓", "急"))}}

    @patch("showcase.arena.llm.ask", return_value={"best": "B", "why": "新意"})
    def test_invisible_sources_and_equal_prompt(self, ask):
        row = showcase.assemble("v1", "D01", self.data, "1:1")
        self.assertEqual(ask.call_count, 2)
        prompts = [x.args[2] for x in ask.call_args_list]
        for i, p in enumerate(prompts):
            self.assertNotIn(["急", "缓"][i], p)
            for banned in ("D1", "/private", "score", *showcase.TEAMS.values()):
                self.assertNotIn(banned, p)
        a, b = row["entries"]
        self.assertEqual(a["choice"], b["choice"])
        self.assertNotEqual(a["source"], b["source"])
        self.assertEqual(a["prompt"].replace("急", "缓"), b["prompt"].replace("急", "缓"))
        for e in (a, b):
            self.assertNotIn("不传给", e["prompt"])
            self.assertNotIn(e["source"], e["prompt"])
            self.assertIn("1:1", e["prompt"])
            self.assertIn(e["line"], e["prompt"])

    @patch("showcase.choose", return_value=(0, "符合要求"))
    def test_complete_pair_set(self, _):
        rows = [showcase.assemble("v1", q, self.data, "1:1") for q in showcase.PICKS]
        with self.assertRaises(ValueError):
            showcase.manifest(rows[:-1], Path("nowhere"))
        with self.assertRaises(ValueError):
            showcase.manifest(rows, Path("nowhere"))
        with patch("showcase.inspect", return_value={"sha256": "duplicated"}):
            with self.assertRaisesRegex(ValueError, "相同"):
                showcase.manifest(rows, Path("nowhere"))
        with patch("showcase.inspect", side_effect=lambda item, folder: {"sha256": item["stem"]}):
            saved = showcase.manifest(rows, Path("nowhere"))
            self.assertEqual(len(saved), len(showcase.PICKS))
        rows[-1]["entries"][0]["stem"] = "../../other-file"
        with patch("showcase.inspect", side_effect=lambda item, folder: {"sha256": item["stem"]}):
            with self.assertRaisesRegex(ValueError, "文件名"):
                showcase.manifest(rows, Path("nowhere"))

    def test_counts_are_aggregate_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bins.db"
            self.assertEqual(showcase.totals(path)["votes"], 0)
            self.assertFalse(path.exists())
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE votes(participant, trial, side, source)")
            db.executemany("INSERT INTO votes VALUES(?,?,?,?)", [
                ("anon1", "p1", "a", "知识库"), ("anon2", "p1", "b", "知识库"),
                ("anon1", "p2", "a", "对照"), ("anon2", "p2", "a", None)])
            db.commit()
            db.close()
            r = showcase.totals(path)
            self.assertEqual((r["browsers"], r["votes"]), (2, 4))
            self.assertNotIn("anon", json.dumps(r))
            self.assertEqual(r["trials"]["p1"], {"知识库": 2})
            self.assertEqual(r["trials"]["p2"]["历史来源不明"], 1)


if __name__ == "__main__":
    unittest.main()
