"""复问工作台。重放真实分步示范和多页测试稿，不读取生产会话。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "think"), str(ROOT / "web")]
from example import STEPS, SAVED, read, replay
from flow import Flow
from net import Net
from runtime import Runtime
from series import PAGE
from test_think import net, fake
from test_guide import verify_art
import thinking


class TimelineTest(unittest.TestCase):
    def setUp(self):
        no_call = patch("runtime.llm._request", side_effect=AssertionError("不得调用文字接口"))
        no_call.start()
        self.addCleanup(no_call.stop)

    def test_examples(self):
        expected = replay(read(STEPS))
        self.assertEqual(read(SAVED), expected)
        displayed = [r for r in thinking.examples() if r.get("series")]
        self.assertEqual(len(displayed), 2)
        for i, (row, source) in enumerate(zip(displayed, expected, strict=True)):
            self.assertNotIn("previous", row)
            self.assertEqual(row["preflight"]["previous"], source["previous"])
            summary = row["series"]
            self.assertIsNone(summary["session"])
            self.assertEqual(summary["number"], i+1)
            self.assertEqual(len(summary["ideas"]), 3)
            self.assertEqual([v["picture"] for v in summary["ideas"]], [v["创意"]["画面"] for v in source["ideas"]])
            self.assertEqual(len(row["art"]), 1)
            for index, image in row["art"].items():
                self.assertEqual(image["round"], i)
                self.assertEqual(image["index"], int(index))
                verify_art(self, image)
                self.assertTrue(image["prompt"].endswith(row["ideas"][int(index)]["制作说明"]))
                self.assertNotIn("/home/", image["prompt"])
                self.assertEqual(summary["ideas"][int(index)]["post"], image["post"])
        self.assertEqual(displayed[1]["series"]["ideas"][1]["repeat"], -0.5)

    def test_two_real_rounds(self):
        example = read(STEPS)
        rt = Runtime(Flow(Net.isolated(), keep=False))
        self.addCleanup(rt.close)
        done = []
        for i, draft in enumerate(example["rounds"]):
            row = rt.guide(example["topic"] + ("！" if i else ""), 3, str(i)*32)
            with self.assertRaises(KeyError):
                rt.series(row["session"])
            for answer in [{"read": example["read"]}]+draft:
                row = rt.sheet(row["session"], stage=row["stage"], answers=answer)
                self.assertNotIn("errors", row)
            done.append(row)
        first, second = [r["session"] for r in done]
        self.assertEqual(rt.step(first)["series"], {"total": 2, "number": 1})
        self.assertEqual(rt.step(second)["series"], {"total": 2, "number": 2})
        # 用户刚评价过，展示的是当前评价。写作时的选择、分项和已用的旧稿仍不变。
        before = rt.series(first)
        iid = done[0]["ideas"][1]["编号"]
        rt.flow.feedback(iid, False)
        updated = rt.series(first)
        self.assertIs(updated["rounds"][0]["ideas"][1]["good"], False)
        self.assertIsNone(updated["rounds"][1]["ideas"][1]["good"])
        rt.flow.feedback(iid, None)
        self.assertEqual(rt.series(first), before)
        self.assertEqual([r["rounds"] for r in rt.recent()["rows"]], [2, 2])
        self.assertEqual(rt.step(first)["preflight"]["previous"], [])
        self.assertEqual(len(rt.step(second)["preflight"]["previous"]), 3)
        self.assertEqual(before["rounds"][1]["ideas"][1]["layers"]["元素"][0]["post"], "E3")
        serialized = json.dumps(before, ensure_ascii=False)
        for field in ("topic_key", "制作说明", "token", "candidates", "候选", "basis", "pool", "read", "上场原因"):
            self.assertNotIn('"' + field + '"', serialized)
        for bad in (-1, 2, True, 1.0, "0"):
            with self.assertRaises(ValueError):
                rt.series(first, bad)
        for bad in ("../subject", [], "", first+"1"):
            with self.assertRaises(ValueError):
                rt.series(bad)

    def test_stable_pages_no_unrelated_rows(self):
        rt = Runtime(Flow(net(), keep=False), fake({"D"+str(i): 2 for i in range(1, 6)}))
        self.addCleanup(rt.close)
        with patch("storage.time.time", return_value=1234567890):
            sessions = []
            for i in range(PAGE+2):
                r = rt.start("便携杯，容量 1.5 升", 1, str(i).zfill(32), wait=True)["result"]
                self.assertEqual(len(r["ideas"]), 1)
                sessions.append(r["session"])
            unrelated = rt.start("便携杯，容量 15 升", 1, "c"*32, wait=True)["result"]
            self.assertEqual(unrelated["series"]["total"], 1)
            rt.store.add_paths("unpublished", rt.store.session(sessions[0])["key"], [])
        data = rt.series(sessions[-1])
        self.assertEqual(data["offset"], PAGE)
        self.assertEqual([r["session"] for r in data["rounds"]], sessions[PAGE:])
        page1 = rt.series(sessions[-1], 0)
        self.assertEqual([r["number"] for r in page1["rounds"]], list(range(1, PAGE+1)))
        self.assertEqual([r["session"] for r in page1["rounds"]], sessions[:PAGE])
        self.assertNotIn(unrelated["session"], json.dumps(page1))
        self.assertEqual(page1["total"], len(sessions))
        self.assertEqual(rt.recent()["rows"][1]["rounds"], len(sessions))

    def test_concurrent_identical_draft(self):
        rt = Runtime(Flow(net(), keep=False))
        self.addCleanup(rt.close)
        writer = fake({"D1": 2})
        steps = [rt.flow.open("看得见的区别", 1) for _ in range(2)]
        for _ in range(4):
            steps = [rt.step(s["session"], writer(s["tasks"])) for s in steps]
        self.assertTrue(all(r["done"] for r in steps))
        self.assertIsNone(steps[1]["series"])
        self.assertEqual(steps[1]["ideas"], [])
        self.assertEqual(rt.series(steps[0]["session"])["total"], 1)
        with self.assertRaises(KeyError):
            rt.series(steps[1]["session"])

    def test_allowed_route(self):
        path = "series/" + "1"*32
        self.assertTrue(thinking.GET.fullmatch(path))
        self.assertTrue(thinking.GET.fullmatch(path+"?offset=999999"))
        for bad in (path+"?offset=1000000", path+"?offset=0&id=xx", path+"?offset=-1", path+"/history", "series/../"):
            self.assertFalse(thinking.GET.fullmatch(bad))
        self.assertNotIn(path, thinking.POST)


if __name__ == "__main__":
    unittest.main()
