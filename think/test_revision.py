"""校样始终由当前服务器保存的原稿派生。不得写回共享历史或向写手发送修改。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "web"), str(ROOT / "think")]
import thinking as w
from revision import proof, RATIOS


def packet(n=2, i=0, **edits):
    return {"ref": "demo-"+str(n), "index": i, "base": EXAMPLES[n]["ideas"][i]["制作说明"],
            "edits": edits, "ratio": ""}


EXAMPLES = w.examples()


class Checks(unittest.TestCase):
    def test_trial_sources_are_separate(self):
        examples=w.trial_examples()
        with patch.object(w,"forward",side_effect=AssertionError("试用示例不应发出请求")):
            for idx,ref in enumerate(["six-breakfast","six-exchange"]):
                for i,v in enumerate(examples[idx]["ideas"]):
                    req={"ref":ref,"index":i,"base":v["制作说明"],"ratio":"","edits":{}}
                    status,body=w.revise(req)
                    self.assertEqual(status,200)
                    self.assertEqual(body["prompt"],req["base"])
            self.assertEqual(w.revise({**req,"ref":"six-../breakfast"})[0],400)
            self.assertEqual(w.revise({**req,"ref":"six-breakfast"})[0],400)
        token="a"*32
        with patch.object(w,"forward",return_value=(200,examples[1])) as gateway:
            self.assertEqual(w.revise({**req,"ref":"six-"+token})[0],200)
            gateway.assert_called_once_with("trial-result/"+token)
        self.assertIsNotNone(w.GET.fullmatch("trial-series/"+token+"?offset=20"))
        self.assertIsNone(w.GET.fullmatch("trial-series/"+token+"?offset=-1"))

    def test_unedited_and_single(self):
        with patch.object(w, "forward", side_effect=AssertionError("样稿校样不应发起任何请求")):
            for n, row in enumerate(EXAMPLES):
                for i, idea in enumerate(row["ideas"]):
                    rc, out = w.revise(packet(n, i))
                    self.assertEqual(rc, 200)
                    self.assertEqual(out["prompt"], idea["制作说明"])
                    self.assertEqual(out["changed"], [])
                    self.assertFalse(out["suggestions"])
                    self.assertFalse(out["checks"]["notes"])
                    self.assertNotIn("session", out)
                    self.assertNotIn("original", out)
                    self.assertNotIn("previous", out["checks"])

    def test_exact_update_requires_explicit_action(self):
        original = deepcopy(EXAMPLES[3])
        before = original["ideas"][1]["创意"]["主要的一句字"]
        change = "换根伞骨，继续陪你走。"
        p = packet(3, 1, line=change)
        copy = deepcopy(p)
        modified = proof(EXAMPLES[3], p)
        self.assertEqual(p, copy)
        self.assertIn(before, modified["prompt"])
        self.assertIn(change, modified["prompt"])
        self.assertIn("标题改动", modified["checks"]["notes"][0]["title"])
        (fix,) = modified["suggestions"]
        self.assertEqual(fix["key"], "E4")
        self.assertIn("木牌写「换伞骨」", fix["value"])
        p["edits"]["E4"] = fix["value"]
        revised = proof(EXAMPLES[3], p)
        self.assertEqual(revised["changed"], ["line", "E4"])
        self.assertNotIn(before, revised["prompt"])
        self.assertEqual(revised["prompt"].count(change), 2)
        self.assertFalse(revised["checks"]["notes"])
        self.assertFalse(revised["suggestions"])
        self.assertEqual(EXAMPLES[3], original)

    def test_conflict_and_broken_lines(self):
        for i in range(2):
            v = proof(EXAMPLES[1], packet(1, i, line="顺路还本书。"))
            self.assertTrue(v["checks"]["notes"])
            self.assertEqual(v["suggestions"], [])
        v = proof(EXAMPLES[2], packet(E4="标题「这里是不同的标题」落款「周六」。"))
        self.assertIn("核对标题", v["checks"]["notes"][0]["title"])
        self.assertFalse(v["suggestions"])
        v = proof(EXAMPLES[2], packet(line=""))
        self.assertTrue(v["checks"]["notes"])
        self.assertFalse(v["suggestions"])
        self.assertNotIn("画面主文案写作", v["prompt"])
        p = packet(0, 0, line="汤在锅里等你。")
        v = proof(EXAMPLES[0], p)
        (fix,) = v["suggestions"]
        self.assertEqual(fix["key"], "E4")
        self.assertIn("副题：无", fix["value"])
        self.assertIn("字体", [q["field"] for q in v["checks"]["notes"][0]["quotes"]])

    def test_proof_cannot_mutate_session(self):
        saved = deepcopy(EXAMPLES[2])
        saved["ideas"][0]["发布前核对"] = "不要把注意事项写上去。"
        saved["preflight"]["previous"] = ["门口的小白狗叼着旧伞，旧稿保密"]
        ref = "0"*32
        p = {**packet(picture="门口的小白狗叼着旧伞，旁边说终身保修。"), "ref": ref}
        with patch.object(w, "forward", return_value=(200, deepcopy(saved))) as get:
            rc, v = w.revise(p)
            get.assert_called_once_with("result/"+ref)
        self.assertEqual(rc, 200)
        self.assertIn("终身保修", str(v["checks"]["notes"]))
        self.assertIn("不要把注意事项写上去", v["prompt"])
        self.assertNotIn("旧稿保密", json.dumps(v, ensure_ascii=False))
        self.assertEqual(v["checks"]["overlaps"][0]["group"], "旧稿")
        self.assertEqual(v["checks"]["overlaps"][0]["number"], 1)
        self.assertNotIn("门口的小白狗叼着旧伞", saved["ideas"][0]["创意"]["画面"])
        self.assertNotIn("prompt", v["checks"])
        with patch.object(w, "forward", return_value=(409, {"error": "还未完成"})):
            self.assertEqual(w.revise(p), (409, {"error": "还未完成"}))

    def test_noncommercial_ratio_and_new_claim(self):
        for r in RATIOS:
            p = {**packet(picture="这是一张竖幅海报。旧伞上贴「免费维修三十天」。"), "ratio": r}
            v = proof(EXAMPLES[2], p)
            self.assertIn("三十天", str(v["checks"]))
            self.assertEqual("成图画幅" in v["prompt"], bool(r))
            if r == "16:9":
                self.assertIn("再核对画幅", str(v["checks"]))
            if r == "2:3":
                self.assertNotIn("再核对画幅", str(v["checks"]))

    def test_outside_fields_and_stale_versions(self):
        for extra in [
                {"ref": "demo--1"}, {"ref": "../login"}, {"ref": 2}, {"ref": "demo-8"},
                {"index": -1}, {"index": True}, {"index": 3}, {"index": "1"},
                {"topic": "换题"}, {"ratio": "0:0"}, {"base": "其他版本"}, {"edits": None},
                {"edits": {"D1": "更换岗位"}}, {"edits": {"picture": ""}}, {"edits": {"read": "影响选岗"}},
                {"edits": {"E2": " "}}, {"edits": {"E4": "☁"*1001}}, {"edits": {"line": "坏\ud800"}},
                {"edits": {"P2": ["替别人修改"]}}, {"edits": {"line": "换\x00字"}},
                {"edits": {"发布前核对": ""}}, {"edits": {"__proto__": "test"}}]:
            with self.subTest(extra=extra):
                self.assertIn(w.revise({**packet(), **extra})[0], (400, 404))
        self.assertNotIn("proof", w.POST)
        self.assertFalse(w.GET.fullmatch("proof"))


if __name__ == "__main__":
    unittest.main()
