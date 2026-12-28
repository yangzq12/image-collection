"""每步只发一份表单。不能替用户作出多选里的决定，只有唯一合法值时可以预填。"""

import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from runtime import Runtime
from test_flow import TOPIC, fixture


class AnswerForms(unittest.TestCase):
    def walkthrough(self, *, plain=False, copy="write"):
        with closing(Runtime()) as rt:
            step = rt.guide(TOPIC, 1, "8" * 32)
            visited = []
            while not step["done"]:
                self.assertEqual(len(step["tasks"]), 1)
                task = step["tasks"][0]
                self.assertEqual(step["story"]["current"]["role"], task["id"])
                self.assertNotIn(task["id"], visited)
                visited.append(task["id"])
                self.assertEqual(set(step["templates"]), {task["id"]})
                value = step["templates"][task["id"]]
                answers = fixture(step["tasks"], plain=plain, copy=copy)
                self.assertEqual(set(value), set(answers[task["id"]]))
                if task["id"] == "elements":
                    self.assertEqual(value["E2"], {"agent": "skip", "why": ""})
                    self.assertEqual(value["E3"]["agent"], "")
                if task["id"] == "read":
                    self.assertEqual(value["agent"], "")
                if task["id"] == "compose":
                    self.assertEqual(value["references"], [])
                step = rt.sheet(step["session"], revision=step["revision"], answers=answers)
                self.assertNotIn("errors", step)
            self.assertNotIn("templates", step)
            self.assertEqual(len(step["ideas"]), 1)
            self.assertEqual(step["read"]["plain"], plain)
            return visited

    def test_creative(self):
        ids = self.walkthrough()
        self.assertEqual(ids[0], "intake")
        self.assertEqual(ids[-1], "compose")

    def test_no_extra_words(self):
        ids = self.walkthrough(copy="none")
        self.assertNotIn("P5", ids)
        self.assertNotIn("E4", ids)

    def test_direct_uses_same_contract(self):
        self.assertEqual(self.walkthrough(), self.walkthrough(plain=True))
