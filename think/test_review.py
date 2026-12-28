"""用独立内存库重放出稿与评价。这里的票不写入任何用户资料。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
from flow import Flow, run
import review
from storage import Store
from test_think import fake, net


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.n = net()
        self.f = Flow(self.n, keep=False)
        self.addCleanup(self.n.store.close)
        self.write = fake({"D1": 2, "D2": 2, "D4": 2})

    def test_vote_snapshot_counts(self):
        f = self.f
        r = run(f, "快递", self.write)
        i = r["ideas"][0]["编号"]
        n = self.n
        self.assertEqual(review.report(n)["ideas"], 3)
        f.feedback(i, True)
        f.feedback(i, True)
        self.assertEqual(review.report(n, "verify")["votes"], 1)
        f.feedback(i, False)
        counts = review.report(n, "inspect", r["trail"][0]["used_items"][0])
        self.assertEqual((counts["won"], counts["lost"]), (0, 1))
        self.assertEqual(counts["by_kind"]["电商商品图"]["lost"], 1)
        self.assertNotIn(i, json.dumps(review.report(n, "links")))
        f.feedback(i, None)
        self.assertEqual(review.report(n)["votes"], 0)
        self.assertFalse(review.report(n, "changes"))
        self.assertNotIn("快递", json.dumps(review.report(n), ensure_ascii=False))

    def test_saved_snapshot_and_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "state.sqlite3"
            src = Store(file)
            self.addCleanup(src.close)
            with self.n.store.mutex:
                self.n.store.conn.backup(src.conn)
            snap = review.snapshot(file)
            self.addCleanup(snap.close)
            self.assertIsNone(snap.file)
            self.assertIsNone(snap.get("overrides"))
            src.set("overrides", {"C01": "在用"})
            self.assertIsNone(snap.get("overrides"))
        run(self.f, "牛奶", self.write)
        self.n.store.set("stats", {})
        with self.assertRaisesRegex(ValueError, "计数"):
            review.report(self.n)
        self.assertEqual(self.n.store.get("stats"), {})
        self.n.store.rows("UPDATE history SET paths='[]'")
        with self.assertRaisesRegex(ValueError, "路径"):
            review.report(self.n)
        self.n.store.rows("DELETE FROM history")
        with self.assertRaisesRegex(ValueError, "未写入"):
            review.report(self.n)
        self.n.store.rate("removed", True)
        with self.assertRaisesRegex(ValueError, "原稿"):
            review.report(self.n)

    def test_manual_recovery(self):
        n, key = self.n, "D1-1"
        n.store.set("stats", {"items": {key: {"checked": 8}}})
        n.refresh()
        self.assertEqual(n.status(key), "停用·条件")
        self.assertTrue(review.action(n, "resume", key, "核验第三品类的适用条件"))
        self.assertFalse(review.action(n, "resume", key, "重复操作"))
        row = review.inventory(n)[key]
        self.assertEqual((row["status"], row["automatic"], row["manual"]), ("在用", "停用·条件", True))
        self.assertTrue(review.action(n, "pause", key, "适用条件仍不清楚"))
        self.assertTrue(review.action(n, "auto", key, "继续使用原有规则"))
        self.assertEqual(n.status(key), "停用·条件")
        self.assertEqual(len(review.changes(n.store, key)), 3)
        self.assertNotIn("reason", str(review.changes(n.store)))
        self.assertIn("继续使用原有规则", str(review.changes(n.store, details=True)))
        for invalid in ("", "  ", "\n", "X"*301, "句\n子", "控制\x00"):
            with self.assertRaises(ValueError):
                review.action(n, "resume", key, invalid)
        n.items[key]["status"] = "候选"
        with self.assertRaises(ValueError):
            review.action(n, "resume", key, "未正式入库")

    def test_new_links(self):
        n = self.n
        path = {"post": "D2", "元素": ["E4"], "表现": ["P4"], "used_items": []}
        n.remember("k", "标题", [path])
        n.credit(path, False, idea="test")
        found = review.links(n)
        self.assertEqual(set(found)-set(n.links), {"D2>E4","E4>P4","D2>P4"})
        for k in set(found)-set(n.links):
            a, b = k.split(">")
            r = found[k]
            self.assertEqual((r["prior"], r["used"], r["judged"], r["lost"]), (0, 1, 1, 1))
            self.assertEqual(r["score"], n.link(a, b))
        n.credit(path, None, idea="test")
        self.assertEqual(review.links(n)["D2>E4"]["judged"], 0)

    def test_candidates_need_repeated_evidence(self):
        table = {"C01": {"甲": {"won": 7, "lost": 3}, "乙": {"won": 3, "lost": 7}}}
        self.assertFalse(review.contrasts(table))
        table["C01"]["乙"] = {"lost": 5}
        self.assertFalse(review.contrasts(table))
        table["C01"]["乙"] = {"lost": 5, "won": 1}
        self.assertEqual(review.contrasts(table), [{"id": "C01", "higher": {"甲": [7,10]}, "lower": {"乙": [1,6]}}])


if __name__ == "__main__":
    unittest.main()
