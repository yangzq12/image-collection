"""盲选程序的离线约束，测试不读正式题干、不发请求。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import arena
import report


class EvaluationTest(unittest.TestCase):
    def test_order(self):
        for exam in (arena.DEV, arena.FINAL):
            for j in range(3):
                first = []
                for q in exam:
                    positions = arena.order(q, (3, 3), j)
                    self.assertEqual(positions, arena.order(q, (3, 3), j))
                    self.assertEqual(len(set(positions)), 6)
                    self.assertEqual(count_teams(positions), [3, 3])
                    first.append(positions[0][0])
                self.assertEqual(sum(first), len(first) / 2)
        self.assertEqual(arena.order("F01", (0, 1), 2), [(1, 0)])

    def test_holdout(self):
        self.assertEqual(len(set(arena.holdout())), 8)
        self.assertEqual(len(set(arena.FINAL)), 48)

    def test_strip_labels(self):
        element = {"决定": "杯子", "为什么": "交代用途", "知识编号": "C42", "岗位": "E1"}
        data = {"创意": {"画面": "海边", "主要的一句字": "走吧", "靠的真相": "赶路",
                       "上场原因": ["高分"], "用的知识": "C12", "岗位": "产品"},
                "元素": {"E1": element}, "表现": {"P2": element}, "编号": "private"}
        slim = arena.slim(data)
        self.assertEqual(set(slim), {"truth", "picture", "line", "elements", "look"})
        self.assertEqual(arena.slim(slim), slim)
        text = arena.display(slim)
        for forbidden in ("岗位", "C42", "C12", "private", "高分", "E1", "知识编号"):
            self.assertNotIn(forbidden, text)

    def test_majority(self):
        with patch("arena.llm.ask", return_value={"best": "A", "why": "理由", "risk": "风险"}) as ask:
            r = arena.review("D01", "题", ["x"], ["y"], "TEST")
            self.assertEqual(ask.call_count, 3)
            self.assertEqual(len({c.kwargs["scope"] for c in ask.call_args_list}), 3)
            self.assertIn("A", {v["best"] for v in r["votes"]})
            self.assertEqual(r["winner"], 1)
            self.assertEqual(arena.review("D02", "题", [], ["y"], "TEST")["winner"], 1)
            self.assertEqual(ask.call_count, 3)

    def test_diversity(self):
        rows = [{"picture": v} for v in ("a", "b", "c")]
        votes = [{"groups": x, "why": "理由"} for x in (["AC", "BD", "EF"], ["AB", "C", "D", "E", "F"],
                                                       list("ABCDEF"))]
        with patch("arena.llm.ask", side_effect=votes):
            r = arena.diversity("D01", rows, rows, "测试")
            self.assertEqual((r["count"], r["size"]), (5, 6))

    def test_no_votes_for_empty_entries(self):
        empty = {"ideas": [], "trail": [], "dropped": []}
        r = {"qid": "D01", "arms": {"system": empty, "again": empty},
             "comparisons": {"again": {"size": 0, "count": 0, "votes": []}}}
        self.assertEqual(report.audit([r], "again"), 1)
        self.assertEqual(report.describe([r], "again")["passed"], 0)
        r["comparisons"]["again"]["count"] = 1
        with self.assertRaisesRegex(ValueError, "未交付"):
            report.audit([r], "again")
        band = {"ideas": [{"picture": "日落", "truth": "傍晚", "line": "", "elements": [], "look": []}]}
        r["arms"]["general"] = band
        r["comparisons"]["general"] = arena.review("D01", "黄昏", [], band["ideas"], "empty")
        r = arena.json.loads(arena.json.dumps(r))
        self.assertEqual(report.audit([r]), 1)
        result = report.describe([r])
        self.assertEqual((result["wins"], result["cast"], result["defaults"]), (0, 0, 3))
        r["comparisons"]["general"]["votes"][0]["best"] = "A"
        with self.assertRaisesRegex(ValueError, "缺交"):
            report.audit([r])

    def test_all_knowledge_text_only(self):
        prompt = arena.all_knowledge()
        self.assertNotIn("restore_prompt", prompt)
        for item in arena.Net.isolated().items:
            self.assertIn(f"〔{item}〕", prompt)

    def test_no_implicit_unsealing(self):
        with self.assertRaises(ValueError):
            arena.topic("H16")
        with self.assertRaises(ValueError):
            arena.file_for("../D01", "D01")

    def test_sealed_review_code_and_evidence(self):
        with tempfile.TemporaryDirectory() as path, patch.object(arena, "OUT", Path(path)), \
                patch.object(arena, "topics", return_value=["假题"]) as topics:
            with self.assertRaises(ValueError):
                arena.topic("F01")
            topics.assert_not_called()
            frozen = {"version": arena.version(), "inputs": arena.evaluation_inputs()}
            arena.write(arena.OUT / "seal.json", frozen)
            self.assertEqual(arena.topic("F01"), "假题")
            frozen["inputs"]["think/arena.py"] = "changed"
            arena.write(arena.OUT / "seal.json", frozen)
            with self.assertRaises(ValueError):
                arena.topic("F01")
            topics.assert_called_once()


def count_teams(rows):
    return [sum(team == t for team, _ in rows) for t in (0, 1)]


if __name__ == "__main__":
    unittest.main()
