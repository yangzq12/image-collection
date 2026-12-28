"""同一岗位只允许一次格式修正。不能在修正中修改其他岗位或进入多稿评审。"""

import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from flow import Flow, Rejected, complete, task_signature
from test_flow import TOPIC, fixture


class RetryTest(unittest.TestCase):
    def setUp(self):
        self.flow = Flow(keep=False)
        self.addCleanup(self.flow.store.close)
        self.tasks = []

    def run_example(self, role, damage, **opts):
        inputs = self.flow.open(TOPIC)

        def do(tasks):
            (work,) = tasks
            self.tasks.append(work)
            data = fixture(tasks, **opts)
            if work["id"] == role and "repair_of" not in work:
                return damage(data)
            return data

        result = complete(self.flow, inputs, do)
        self.assertTrue(result["done"])
        counts = Counter(task["id"] for task in self.tasks)
        self.assertEqual(dict((k, v) for k, v in counts.items() if v > 1), {role: 2})
        first, second = (v for v in self.tasks if v["id"] == role)
        self.assertEqual(second["repair_of"], task_signature(first))
        self.assertEqual(first["rules"], second["rules"])
        self.assertEqual(first["schema"], second["schema"])
        self.assertEqual(first["choice"], second["choice"])
        self.assertTrue(second["input"].startswith(first["input"]))
        self.assertEqual(len(result["ideas"]), 1)
        return result

    def test_wrong_post_method(self):
        self.run_example("concept", lambda a: {"concept": {**a["concept"], "item": "P4-only"}})

    def test_unsupported_claim(self):
        r = self.run_example("E4", lambda a: {"E4": {**a["E4"], "line": "单件 98 元"}})
        self.assertNotIn("98 元", r["ideas"][0]["制作说明"])

    def test_unsuitable_agent(self):
        r = self.run_example(
            "elements",
            lambda a: {"elements": {**a["elements"], "E2": {"agent": "E2-base", "why": "增加动作"}}},
        )
        self.assertIsNone(r["story"]["assigned"]["E2"]["agent"])

    def test_schema_correction_and_missing(self):
        self.run_example("P4", lambda a: None)

    def test_missing_answer(self):
        self.run_example("P2", lambda a: {})

    def test_information_only(self):
        self.run_example(
            "compose",
            lambda a: {"compose": {**a["compose"], "references": ["不存在的图片"]}},
            plain=True,
        )

    def test_unexpected_task_rejected_no_replacement(self):
        current = self.flow.open(TOPIC)
        replies = []

        def corrupt(tasks):
            replies.extend(tasks)
            return {**fixture(tasks), "P1": {"design": "越权写入"}}

        with self.assertRaises(Rejected) as error:
            complete(self.flow, current, corrupt)
        self.assertEqual(error.exception.tasks, ["intake"])
        self.assertEqual(len(replies), 2)
        self.assertEqual(self.flow.resume(current["session"]), current)
        self.assertNotIn("越权写入", replies[-1]["input"])
        self.assertEqual(self.flow.store.history_size(), 0)
