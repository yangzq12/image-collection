"""仅用本地文本夹具和已发布档案复核，不接触在线写手或试验缓存。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import evidence as ev
import arena


def fake():
    step = lambda name: {"决定": name, "为什么": "互相对照", "知识编号": "", "隐藏": "private"}
    idea = {"创意": {"岗位": "D1 人心", "知识编号": "C10", "画面": "两把椅子", "主要的一句字": "来了",
                   "靠的真相": "同桌", "编号": "private"},
            "元素": {"E5": step("标注"), "E1": step("椅子")}, "表现": {"P2": step("视角")},
            "任务": "private"}
    main = {"ideas": [idea], "trail": [{"post": "D1", "item": "C10", "focus": None, "used_items": ["C10"],
                                        "job": "private"}], "dropped": [], "session": "private"}
    other = {"ideas": [{**arena.slim(idea), "line": value, "owner": "private"} for value in "甲乙丙"],
             "candidates": ["private"]}
    with patch("arena.llm.ask", return_value={"best": "A", "why": "具体", "risk": "B 看不清", "other": "private"}):
        result = arena.review("D01", "椅子", list(map(arena.slim, main["ideas"])), other["ideas"], "")
    return json.loads(ev.dump({"qid": "D01", "brief": "椅子", "version": "v", "token": "private",
                               "arms": {"system": main, "general": other, "secret": "private"},
                               "comparisons": {"general": result}}))


class ArchiveTest(unittest.TestCase):
    def test_public_observations_and_private_prompts(self):
        source = "data/observe/library.json"
        original = arena.read(ev.EVIDENCE / "index.json")["seal"]["inputs"][source]
        with TemporaryDirectory() as directory:
            copied = Path(directory) / "library.json"
            copied.write_bytes((ev.ROOT / source).read_bytes())
            self.assertFalse(any("restore_prompt" in row for row in arena.read(copied).values()))
            ev.verify_observations(copied, original)
            with self.assertRaisesRegex(ValueError, "封存"):
                ev.verify_observations(copied, "0"*64)
            private = copied.with_name("restore-prompts.json")
            private.write_text("{}")
            with self.assertRaisesRegex(ValueError, "不对应"):
                ev.verify_observations(copied, original)
            private.write_text(json.dumps(dict.fromkeys(arena.read(copied), "wrong")))
            with self.assertRaisesRegex(ValueError, "原始观察摘要"):
                ev.verify_observations(copied, original)
            copied.write_text("{}")
            with self.assertRaisesRegex(ValueError, "封存"):
                ev.verify_observations(copied, original)

    def audit(self, rows):
        return ev.audit("release", rows, {"version": "v"}, layout={"release": {"general": ["D01"]}})

    def test_redaction_and_order(self):
        original = fake()
        out = ev.reduce_record(original, ["general"])
        text = ev.dump(out)
        self.assertNotIn("private", text)
        published = json.loads(text)
        self.assertEqual(ev.shown_digest([original]), ev.shown_digest([published]))
        self.assertEqual(self.audit([published])["general"]["cast"], 3)
        reordered = json.loads(json.dumps(out, sort_keys=True))
        self.assertEqual(reordered, out)
        self.assertNotEqual(ev.shown_digest([out]), ev.shown_digest([reordered]))
        self.assertEqual(ev.scoreline(out), "1/3")

    def test_tampering(self):
        r = ev.reduce_record(fake(), ["general"])
        for bad in ([], [r, r], [{**r, "version": "wrong"}], [{**r, "raw": "bad"}]):
            with self.assertRaises(ValueError):
                self.audit(bad)
        for path, v in [
                (["comparisons", "general", "winner"], 0),
                (["comparisons", "general", "votes", 0, "order"], []),
                (["comparisons", "general", "votes", 0, "index"], 22),
                (["arms", "system", "trail", 0, "item"], "C29"),
                (["arms", "general", "ideas"], []),
                (["arms", "system", "ideas"], [])]:
            out = deepcopy(r)
            d = out
            for k in path[:-1]:
                d = d[k]
            d[path[-1]] = v
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.audit([out])

    def test_cost_separation(self):
        v = {"model": arena.llm.TEXT, "tokens": [12, 5], "cached": 4, "ok": True,
             "usd": arena.llm.usd(12, 5, 4), "ref": "private"}
        out = ev.official_cost([{**v, "step": "思路·创意"}, {**v, "step": "official·F01·system·创意", "ok": False},
                                {**v, "step": "official·F01·盲测·again"}, {"step": "official·F01", "reserve": 42}])
        self.assertEqual(set(out["groups"]), {"首次·知识库", "复问·评审"})
        self.assertEqual(out["interrupted"], [{"id": "F01", "group": "首次·知识库", "output": 5}])
        self.assertNotIn("private", ev.dump(out))
        for k, val in (("usd", 2.1), ("uncertain", True), ("model", "another")):
            with self.assertRaises(ValueError):
                ev.official_cost([{**v, "step": "official·F01·again·元素", k: val}])

    @unittest.skipUnless((ev.EVIDENCE / "index.json").exists(), "未发布线上验收稿")
    def test_archive_recount_offline(self):
        with patch("arena.llm._request", side_effect=AssertionError("禁止联网")):
            runs, stats, frozen = ev.read_archive()
            data = ev.web_result(runs, stats, frozen)
            self.assertEqual(data, arena.read(ev.WEB))
            self.assertEqual(ev.text_report(runs, stats, frozen), (ev.ROOT / "docs/think-results.md").read_text())
            self.assertEqual(len(data["rows"]), 48)
            self.assertEqual(len(data["repeat"]), 6)
            self.assertEqual([x["n"] for x in data["controls"]], [8, 8])


if __name__ == "__main__":
    unittest.main()
