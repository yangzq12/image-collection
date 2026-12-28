"""核对创作每份模板的任务编号、空白判断与修改轮次。"""

import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from runtime import Runtime
from storage import pack
from test_flow import TOPIC, UPDATE, fixture


class AnswerForms(unittest.TestCase):
    def walkthrough(self, plain=False):
        with closing(Runtime()) as rt:
            step = rt.guide(TOPIC, 3, "8" * 32)
            while not step["done"]:
                rows = step["templates"]
                stage = step["stage"]
                self.assertEqual(set(rows), {t["id"] for t in step["tasks"]})
                if stage == "修改" and not plain:
                    answers = {
                        "fix-2": {"picture": UPDATE[1], "line": "来取钥匙", "note": "改动", "ok": True}
                    }
                else:
                    answers = fixture(
                        step["tasks"],
                        plain=plain,
                        needs=["E2", "E4", "P3"],
                        fail=[2] if step["revision"] == "核对-1" else [],
                    )
                for task, answer in answers.items():
                    row = rows[task]
                    self.assertEqual(set(row), set(answer))
                    for k, name in [
                        ("fit", "post"),
                        ("ideas", "path"),
                        ("slots", "post"),
                        ("order", "letter"),
                        ("rows", "no"),
                    ]:
                        if k in row:
                            self.assertEqual(
                                sorted(v[name] for v in row[k]), sorted(v[name] for v in answer[k])
                            )
                if stage == "盲读":
                    self.assertNotIn("内部委托", pack(step))
                    self.assertTrue(
                        all(v == {"message": "", "evidence": "", "clear": None} for v in rows.values())
                    )
                if not plain and step["revision"] == "核对-2":
                    self.assertEqual(rows["gate"]["rows"][0]["core"], "钥匙")
                    self.assertIsNone(rows["gate"]["rows"][0]["same_core"])
                step = rt.sheet(step["session"], revision=step["revision"], answers=answers)
                self.assertNotIn("errors", step, step.get("errors"))
            self.assertNotIn("templates", step)
            self.assertEqual(len(step["ideas"]), 3)

    def test_creative(self):
        self.walkthrough()

    def test_plain(self):
        self.walkthrough(True)
