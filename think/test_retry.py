"""拆分材料后只更正出错任务，不收费，不触及正式记录。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from flow import complete, corrections
from runtime import Runtime
from test_flow import TOPIC, fixture


class ScopedRetry(unittest.TestCase):
    def setUp(self):
        self.rt = Runtime()
        self.addCleanup(self.rt.close)
        self.flow = self.rt.flow

    def run_example(self, damage, plain=False):
        seen = {}

        def writer(tasks):
            stage = tasks[0]["stage"]
            seen.setdefault(stage, []).append(tasks)
            data = fixture(tasks, needs=["E2"] if not plain else [], plain=plain)
            if len(seen[stage]) == 1:
                damage(stage, data)
            return data

        result = complete(self.flow, self.flow.open(TOPIC), writer)
        self.assertEqual(len(result["ideas"]), 3)
        return seen

    def test_product_only(self):
        def damage(stage, data):
            if stage == "创意":
                data["product"]["ideas"][0]["basis"] = ""

        seen = self.run_example(damage)
        self.assertEqual([t["id"] for t in seen["创意"][1]], ["product"])

    def test_siblings_and_blind(self):
        def damage(stage, data):
            if stage == "创意":
                data["product"]["ideas"][0]["basis"] = "只能让产品看到的内容"
                data["idea"]["ideas"][1]["item"] = "不在清单里"
            if stage == "盲读":
                data["B-2"]["message"] = ""
                data["B-2"]["evidence"] = "上次读者的内容"
            if stage == "元素":
                data["E-1"]["slots"][0]["basis"] = "只给第一份的内容"
                data["E-3"]["slots"][0]["design"] = ""

        seen = self.run_example(damage)
        for stage, key in [("创意", "idea"), ("元素", "E-3"), ("盲读", "B-2")]:
            first, again = seen[stage]
            self.assertEqual([v["id"] for v in again], [key])
            task = again[0]
            self.assertNotIn("的内容", task["input"])
            if stage == "盲读":
                self.assertEqual(task["input"], first[1]["input"])
                self.assertNotIn("内部委托", task["input"])
            if stage == "创意":
                self.assertNotIn("例子　", task["input"])
                self.assertIn("不在清单里", task["input"])

    def test_schema_correction_and_missing(self):
        def damage(stage, data):
            if stage == "创意":
                del data["product"]
            if stage == "盲读":
                del data["B-3"]["clear"]

        seen = self.run_example(damage)
        self.assertEqual([t["id"] for t in seen["创意"][1]], ["product"])
        self.assertEqual([t["id"] for t in seen["盲读"][1]], ["B-3"])

    def test_information_only(self):
        def damage(stage, data):
            if stage == "信息":
                data["I-2"]["slots"][0]["basis"] = ""

        seen = self.run_example(damage, True)
        self.assertEqual([t["id"] for t in seen["信息"][1]], ["I-2"])

    def test_unassigned_error_stays_private(self):
        tasks = [dict(id=i, input=i, rules="", stage="创意") for i in ("idea", "product")]
        out = corrections(tasks, {"idea": {}, "product": {}}, ["未确定来源的内容"])
        self.assertEqual(len(out), 2)
        self.assertTrue(all("未确定来源的内容" not in v["input"] for v in out))

    def test_refuse_replacement_of_unrequested_work(self):
        def damaged(tasks):
            data = fixture(tasks)
            if tasks[0]["stage"] == "盲读":
                if len(tasks) == 3:
                    data["B-1"]["message"] = ""
                else:
                    data["B-2"] = {}
            return data

        with self.assertRaisesRegex(ValueError, "与派工不符"):
            complete(self.flow, self.flow.open(TOPIC), damaged)
