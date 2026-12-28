"""测试创意材料、独立编辑修改、归功、过期轮次和恢复，全程使用本地数据夹具。"""

import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from review import recount
from runtime import Busy, Runtime
from storage import pack
from test_flow import TOPIC, UPDATE, fixture


class EditorialTest(unittest.TestCase):
    def setUp(self):
        self.rt = Runtime()
        self.addCleanup(self.rt.close)
        self.step = self.rt.guide(TOPIC, 3, "a" * 32)
        self.sid = self.step["session"]

    def submit(self, answers=None):
        answers = answers or fixture(self.step["tasks"])
        self.step = self.rt.sheet(self.sid, revision=self.step["revision"], answers=answers)
        self.assertFalse(self.step.get("errors"), self.step.get("errors"))

    def test_no_how_no_examples(self):
        self.submit()
        s = self.rt.store.session(self.sid)
        self.assertEqual(s["paths"][0]["post"], "D2")
        packets = {t["id"]: t["input"] for t in self.step["tasks"]}
        self.assertEqual(set(packets), {"product", "idea"})
        self.assertIn("例子　", packets["product"])
        self.assertNotIn("【岗位 D2", packets["idea"])
        self.assertNotIn("【岗位 D4", packets["product"])
        text = packets["idea"]
        for p in s["paths"]:
            if p["post"] == "D2":
                self.assertTrue(
                    all(self.rt.flow.net.items[k]["how"] in packets["product"] for k in p["items"])
                )
                continue
            for k in p["items"]:
                item = self.rt.flow.net.items[k]
                self.assertIn(item["why"], text)
                self.assertIn(item["check"], text)
                self.assertNotIn(item["how"], text)
                self.assertFalse(any(v["see"] in text for v in item["examples"]))
        self.assertNotIn("例子　", text)

    def test_independent_knowledge(self):
        self.submit()
        self.submit()
        self.assertNotIn("topic", self.step)
        self.submit()
        answers = fixture(self.step["tasks"])
        answers["gate"]["rows"][0].update(principle_ok=False, principle_why="缺少做法需要的事实")
        self.submit(answers)
        self.submit()
        self.assertTrue(self.step["done"])
        self.assertEqual(len(self.step["ideas"]), 3)
        self.assertFalse(self.step["trail"][0]["item"])
        self.assertEqual(self.step["trail"][0]["checked"], [])
        self.assertIn("缺少做法", self.step["ideas"][0]["创意"]["适用判断"])
        self.assertEqual(recount(self.rt.flow.net)["ideas"], 3)

    def test_cannot_swap_packets(self):
        self.submit()
        a = fixture(self.step["tasks"])
        a["product"]["ideas"][0], a["idea"]["ideas"][0] = a["idea"]["ideas"][0], a["product"]["ideas"][0]
        wrong = self.rt.sheet(self.sid, revision=self.step["revision"], answers=a)
        self.assertIn("errors", wrong)
        self.assertEqual(self.rt.sheet(self.sid), self.step)

    def test_edit_boundary(self):
        self.submit()
        self.submit()
        first = self.step
        self.submit()
        answers = fixture(self.step["tasks"])
        answers["gate"]["rows"][1].update(self_contained=False)
        self.submit(answers)
        edit = self.step["tasks"]
        self.assertEqual([v["id"] for v in edit], ["fix-2"])
        self.assertIn("例子　", edit[0]["input"])
        self.assertEqual(set(edit[0]["schema"]["properties"]), {"ok", "picture", "line", "note"})
        self.submit(
            {"fix-2": {"ok": True, "picture": UPDATE[1], "line": "找钥匙", "note": "让钥匙轮廓更明确"}}
        )
        self.assertEqual(self.step["stage"], "盲读")
        self.assertNotIn("内部委托", pack(self.step))
        self.assertEqual(len(self.step["tasks"]), 1)
        with self.assertRaises(Busy):
            self.rt.sheet(self.sid, revision=first["revision"], answers=fixture(first["tasks"]))
        self.submit()
        a = fixture(self.step["tasks"])
        row = a["gate"]["rows"][0]
        row["core"] = "换掉了原先的核心"
        self.assertIn("errors", self.rt.sheet(self.sid, revision=self.step["revision"], answers=a))
        row.update(core="钥匙", same_core=False, why="核心变了")
        self.submit(a)
        self.submit()
        self.assertEqual([r["no"] for r in self.step["trail"]], [1, 3])
        self.assertEqual(len(self.step["review"]["readings"]), 4)
        self.assertEqual(len(self.step["dropped"]), 1)
        with self.assertRaises(ValueError):
            self.rt.select(self.sid, 2)
        self.assertEqual(self.rt.select(self.sid, 3)["preference"], "奇")
        self.assertEqual(self.rt.select(self.sid, 1)["preference"], "稳")
        self.assertEqual(recount(self.rt.flow.net)["votes"], 1)

    def test_queue_and_confirmation(self):
        with closing(Runtime(writer=fixture)) as rt:
            job = rt.start(TOPIC, 3, "e" * 32, wait=True, profile={"steady": 4, "fresh": 0})
            self.assertEqual(job["state"], "done", job["error"])
            self.assertEqual([x["post"] for x in job["result"]["trail"]][::2], ["D2", "D1"])
            with self.assertRaises(Busy):
                rt.start(TOPIC, 3, "e" * 32, profile={"steady": 0, "fresh": 0})
            self.assertEqual(rt.sheet(job["session"])["ideas"], job["result"]["ideas"])

    def test_direct_does_not_adapt(self):
        with closing(Runtime(writer=lambda tasks: fixture(tasks, plain=True))) as rt:
            job = rt.start(TOPIC, 3, wait=True)
            self.assertEqual(job["state"], "done", job.get("error"))
            self.assertEqual(rt.select(job["session"], 2)["preference"], "")
            self.assertTrue(
                all(p["元素"] == ["E5"] and p["表现"] == ["P1"] for p in job["result"]["trail"])
            )
