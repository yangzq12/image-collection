"""自动写作生命周期。测试期间不调用接口。"""
import sys
from pathlib import Path
from threading import Event
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from flow import Flow
from llm import ProviderError
from runtime import Runtime, Busy
from test_think import fake, net

TOKEN = "a" * 32
WRITE = fake({"D1": 2, "D2": 2, "D3": 2})


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.rt = Runtime(Flow(net(), keep=False), WRITE)
        self.addCleanup(self.rt.close)

    def wait(self, token, state):
        for _ in range(100):
            v = self.rt.status(token)
            if v["state"] == state:
                return v
            time.sleep(0.01)
        self.fail(str((v["stage"], v["state"], v["error"])))

    def test_repeated_request(self):
        rt = self.rt
        result = rt.start("题", 3, TOKEN, wait=True)
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["completed"], 4)
        self.assertEqual(rt.start("题", 3, TOKEN), result)
        with self.assertRaises(Busy):
            rt.start("另一题", 1, TOKEN)
        self.assertEqual(len(rt.recent()["rows"]), 1)
        iid = result["result"]["ideas"][0]["编号"]
        rt.flow.feedback(iid, True)
        self.assertEqual(rt.recent()["rows"][0]["liked"], 1)
        self.assertEqual(rt.network()["history"], 1)

    def test_past_pictures_frozen_for_check(self):
        rt = self.rt
        one = rt.start("原题一", 2, TOKEN, wait=True)["result"]
        pictures = [p["创意"]["画面"] for p in one["ideas"]]
        self.assertEqual(len(pictures), 2)
        self.assertEqual(one["preflight"]["previous"], [])
        self.assertEqual(len(one["preflight"]["drafts"]), 2)
        two = rt.start("原题一", 2, "b"*32, wait=True)["result"]
        self.assertCountEqual(two["preflight"]["previous"], pictures)
        self.assertEqual(rt.step(one["session"])["preflight"], one["preflight"])
        self.assertEqual(rt.step(two["session"])["preflight"], two["preflight"])
        other = rt.start("完全不同的题目", 1, "c"*32, wait=True)["result"]
        self.assertFalse(other["preflight"]["previous"])

    def test_retry_after_provider_error(self):
        seen = []
        def sometimes(tasks):
            seen.append(tasks[0]["stage"])
            if len(seen) == 3:
                raise ProviderError("没有收到答案")
            return WRITE(tasks)
        rt = self.rt
        rt.writer = sometimes
        job = rt.start("主图", 2, TOKEN, wait=True)
        self.assertEqual((job["state"], job["stage"]), ("failed", "元素"))
        self.assertFalse(rt.network()["history"])
        final = rt.retry(TOKEN, wait=True)
        self.assertEqual(final["state"], "done")
        self.assertEqual(seen, ["审题", "创意", "元素", "元素", "表现"])
        self.assertEqual(final, rt.retry(TOKEN))
        self.assertEqual(len(rt.recent()["rows"]), 1)

    def test_stop_in_flight_and_conflicting_topics(self):
        rt = self.rt
        ready, release = Event(), Event()
        self.addCleanup(release.set)
        def slow(tasks):
            ready.set()
            release.wait(4)
            return WRITE(tasks)
        rt.writer = slow
        rt.start("设 计", 2, TOKEN)
        self.assertTrue(ready.wait(3))
        self.assertEqual(rt.start("设 计", 2, TOKEN)["state"], "running")
        with self.assertRaises(Busy):
            rt.start("设计。", 2, "b" * 32)
        self.assertEqual(rt.stop(TOKEN)["state"], "stopping")
        release.set()
        self.assertEqual(self.wait(TOKEN, "stopped")["stage"], "创意")
        self.assertEqual(rt.retry(TOKEN, wait=True)["state"], "done")

    def test_interrupted_service(self):
        rt = self.rt
        with patch.object(rt, "dispatch"):
            rt.start("任务", 1, TOKEN)
        rt.recover()
        self.assertEqual(rt.status(TOKEN)["state"], "queued")
        rt.store.rows("UPDATE jobs SET owner='999999999/0'")
        rt.recover()
        self.assertEqual(rt.status(TOKEN)["state"], "failed")
        self.assertEqual(rt.retry(TOKEN, wait=True)["state"], "done")

    def test_manual_takeover_after_stop(self):
        rt = self.rt
        with patch.object(rt, "dispatch"), patch("runtime.llm.do", side_effect=AssertionError("手工接手不调用模型")):
            rt.start("自动切换手工", 2, TOKEN)
            sid = rt.status(TOKEN)["session"]
            with self.assertRaises(Busy):
                rt.step(sid, {})
            rt.stop(TOKEN)
            step = rt.step(sid)
            for _ in range(4):
                step = rt.step(sid, WRITE(step["tasks"]))
            self.assertEqual(len(step["ideas"]), 2)
            self.assertEqual(rt.status(TOKEN)["state"], "done")
            self.assertEqual(rt.retry(TOKEN)["result"], step)
            self.assertEqual(rt.step(sid), step)
            with self.assertRaises(KeyError):
                rt.step([])

    def test_bad_inputs(self):
        rt = self.rt
        for token in ("../", "?", 3, []):
            with self.assertRaises(ValueError):
                rt.status(token)
        with self.assertRaises(KeyError):
            rt.status(TOKEN)
        with self.assertRaises(ValueError):
            rt.recent(-1)
        with patch("runtime.llm.config", side_effect=ProviderError("未配置")):
            rt.writer = None
            with self.assertRaises(ProviderError):
                rt.start("题")
            self.assertFalse(rt.recent()["rows"])

    def test_guided_writing_no_billing(self):
        rt = self.rt
        rt.writer = None
        with patch("runtime.llm.config", side_effect=AssertionError("不得读取密钥")), \
                patch("runtime.llm.do", side_effect=AssertionError("不得发送请求")):
            first = rt.guide("新开张", 2, TOKEN)
            self.assertEqual(first, rt.guide("新开张", 2, TOKEN))
            self.assertEqual(first["fields"]["posts"], ["D1", "D2", "D3", "D4", "D5"])
            self.assertEqual(len(rt.recent()["rows"]), 1)
            self.assertEqual(rt.recent()["rows"][0]["state"], "manual")
            with self.assertRaises(Busy):
                rt.guide("新开张", 3, TOKEN)
            sid = first["session"]
            s = rt.sheet(sid, stage="审题", answers={})
            self.assertTrue(s["errors"])
            self.assertEqual(rt.sheet(sid), first)
            for stage in ("审题", "创意", "元素", "表现"):
                self.assertEqual(s["stage"], stage)
                if stage == "创意":
                    self.assertEqual(len(s["fields"]["paths"]), 2)
                if stage in ("元素", "表现"):
                    self.assertEqual([p["id"] for p in s["fields"]["paths"]], [t["id"] for t in s["tasks"]])
                answer = WRITE(s["tasks"])
                s = rt.sheet(sid, stage=s["stage"], answers=answer)
                with self.assertRaises(Busy):
                    rt.sheet(sid, stage=stage, answers=answer)
            self.assertTrue(s["done"])
            self.assertEqual(rt.guide("新开张", 2, TOKEN), s)
            self.assertEqual(len(s["ideas"]), 2)
            self.assertEqual(rt.recent()["rows"][0]["state"], "done")
            self.assertEqual(len(rt.flow.net.past(rt.flow._get(sid)["key"])), 2)

    def test_hand_off_and_size(self):
        rt = self.rt
        with patch.object(rt, "dispatch"):
            rt.start("中途停止", 2, TOKEN)
            sid = rt.status(TOKEN)["session"]
            with self.assertRaises(Busy):
                rt.sheet(sid)
            rt.stop(TOKEN)
            self.assertEqual(rt.sheet(sid)["kind"], "auto")
            for wrong in (["x"], {"x": "长" * 33000}, {"x": float("nan")}, {"x": chr(0xDFFF)}):
                with self.assertRaises(ValueError):
                    rt.sheet(sid, stage="审题", answers=wrong)
            for k in ("", [], None, "1"*30):
                with self.assertRaises(ValueError):
                    rt.guide("新开张", 2, k)
                with self.assertRaises(ValueError):
                    rt.sheet(k)
            self.assertEqual(rt.status(TOKEN)["stage"], "审题")

    def test_queue_limit_and_pagination(self):
        rt = self.rt
        with patch.object(rt, "dispatch"):
            for i in range(6):
                rt.start("一条题目" + str(i))
            with self.assertRaises(Busy):
                rt.start("另一条")
        a = rt.recent(4)
        b = rt.recent(4, 4)
        self.assertTrue(a["more"])
        self.assertFalse(b["more"])
        self.assertEqual(len({r["sid"] for r in a["rows"] + b["rows"]}), 6)
        self.assertEqual(rt.stop(a["rows"][0]["token"])["state"], "stopped")


if __name__ == "__main__":
    unittest.main()
