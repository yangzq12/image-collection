"""逐步提交、边界校验、任务幂等与知识统计。"""

import json
import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from review import outcomes, recount
from runtime import Busy, Runtime
from storage import pack
from test_flow import TOPIC, fixture


class EditorialTest(unittest.TestCase):
    def setUp(self):
        self.rt = Runtime()
        self.addCleanup(self.rt.close)
        self.step = self.rt.guide(TOPIC, 1, "a" * 32)
        self.sid = self.step["session"]

    def advance(self, **options):
        current = self.step
        self.step = self.rt.sheet(
            self.sid, revision=current["revision"], answers=fixture(current["tasks"], **options)
        )
        self.assertNotIn("errors", self.step)
        self.assertNotEqual(current["revision"], self.step["revision"])

    def test_current_packet_frozen_and_no_material_in_instructions(self):
        self.advance()
        self.advance()
        (work,) = self.step["tasks"]
        self.assertEqual(work["id"], "concept")
        self.assertIn("D2", pack(work["choice"]))
        self.assertIn("可用方法资料", work["input"])
        self.assertNotIn(TOPIC, work["rules"])
        self.assertNotIn("example", work["rules"])
        self.rt.flow.net.override(work["methods"][0]["id"], "停用·人工", "手动测试")
        self.assertEqual(self.rt.sheet(self.sid), self.step)

    def test_invalid_edit_cannot_override_earlier_fields(self):
        while self.step["tasks"][0]["id"] != "P1":
            self.advance()
        data = fixture(self.step["tasks"])
        data["P1"]["E1"] = "偷换主角"
        current = self.rt.sheet(self.sid, revision=self.step["revision"], answers=data)
        self.assertIn("errors", current)
        self.assertEqual(self.step, self.rt.sheet(self.sid))
        self.advance()

    def test_one_question_cannot_accept_another_role(self):
        one = self.step
        self.advance()
        with self.assertRaises(Busy):
            self.rt.sheet(self.sid, revision=one["revision"], answers=fixture(one["tasks"]))
        mistake = self.rt.sheet(self.sid, revision=self.step["revision"], answers=fixture(one["tasks"]))
        self.assertIn("errors", mistake)
        self.assertEqual(self.step, self.rt.sheet(self.sid))

    def test_incompatible_agent_refused(self):
        self.advance()
        answers = fixture(self.step["tasks"], copy="none", agent="D3")
        bad = self.rt.sheet(self.sid, revision=self.step["revision"], answers=answers)
        self.assertIn("errors", bad)
        self.assertEqual(bad["story"], self.step["story"])
        self.advance(copy="none")

    def test_queue_and_confirmation(self):
        with closing(Runtime(writer=fixture)) as rt:
            args = {"topic": TOPIC, "token": "e" * 32, "wait": True, "ratio": "3:4", "focus": ["C02"]}
            job = rt.start(**args)
            self.assertEqual(job["state"], "done")
            self.assertEqual(rt.start(**args), job)
            for updated in (
                {"ratio": ""},
                {"topic": "另一版"},
                {"focus": []},
                {"materials": {"intro": "不同"}},
            ):
                with self.assertRaises(Busy):
                    rt.start(**{**args, **updated})
            self.assertEqual(recount(rt.flow.net)["votes"], 0)
            with self.assertRaises(ValueError):
                rt.select(job["session"], 2)
            self.assertTrue(rt.select(job["session"], 1)["changed"])
            self.assertFalse(rt.select(job["session"], 1)["changed"])
            self.assertEqual(recount(rt.flow.net)["votes"], 1)
            self.assertEqual(outcomes(rt.store)["创意"]["采用会话"], 1)
            self.assertTrue(rt.select(job["session"], 0)["changed"])
            self.assertEqual(recount(rt.flow.net)["votes"], 0)

    def test_step_history_verified_without_topic_or_customer_details(self):
        while not self.step["done"]:
            self.advance(plain=True)
        report = outcomes(self.rt.store)
        self.assertNotIn(TOPIC, pack(report))
        self.assertEqual(report["说明"]["已执行"] + report["说明"]["无需处理"], 18)
        raw = self.rt.store.session(self.sid)
        raw["story"]["steps"][-1]["changes"][0]["before"] = "损坏"
        self.rt.store.save(raw)
        with self.assertRaisesRegex(ValueError, "变更"):
            outcomes(self.rt.store)

    def test_raw_input_cannot_supply_a_made_up_record(self):
        with self.assertRaises(ValueError):
            self.rt.sheet(
                self.sid, revision=self.step["revision"], answers={"intake": {"records": ["x" * 100000]}}
            )
        with self.assertRaises(ValueError):
            self.rt.sheet(self.sid, revision=self.step["revision"], answers=json.loads('{"test":NaN}'))
        self.assertEqual(self.rt.sheet(self.sid), self.step)
