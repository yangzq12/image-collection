"""持续学图只使用待复核材料。已上线文件和生产反馈须保持隔离。"""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import learn
from build import DATA, read, write
from net import Net
from storage import Store


class StudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.rounds = learn.plans()
        cls.preview = learn.compile_rounds()
        cls.plan = cls.rounds["b2"]
        cls.rows = read(learn.BASE / "b2/review.json")
        cls.specs = read(learn.BASE / "methods.json")

    def test_excludes_legacy_and_holdout(self):
        used = learn.exclude(DATA)
        self.assertTrue(set(read(DATA / "exam/holdout.json")) <= used)
        self.assertTrue(set(read(DATA / "learn/b1/map.json").values()) <= used)
        self.assertTrue({p for c in read(DATA.parent / "observe/cards.json") for p in c["cases"]} <= used)
        for plan in self.rounds.values():
            rows = plan["selection"].values()
            names = {r["pic"] for r in rows}
            self.assertFalse(used & names)
            self.assertEqual(len(names), len(rows))
            self.assertEqual(len(names), 40)
            used.update(names)
        key = next(iter(used)).split("/")[1]
        alias = {"new/" + key: {"core": "一句话", "idea": "图", "keys": [1]}}
        self.assertFalse(learn.eligible(alias, used))

    def test_fixed_plan_and_tamper(self):
        pool = learn.eligible(self.lib, learn.exclude(DATA))
        self.assertEqual(self.plan["selection"], learn.draw("b2", dict(reversed(list(pool.items())))))
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            _, rounds = learn.plans(base=base, more=True)
            self.assertEqual(rounds["b2"], self.plan)
            changed = copy.deepcopy(self.plan)
            changed["selection"]["R01"]["pic"] = read(DATA / "exam/holdout.json")[0]
            write(base / "b2/plan.json", changed)
            with self.assertRaisesRegex(ValueError, "抽样已改变"):
                learn.plans(base=base)
            self.assertEqual(read(base / "b2/plan.json"), changed)
        with self.assertRaises(ValueError):
            learn.draw("../b2", pool)
        with self.assertRaisesRegex(ValueError, "只选出"):
            learn.draw("b2", {})

    def test_reject_inconsistent_or_incomplete_reviews(self):
        self.assertEqual(len(learn.reviewed(self.plan, self.rows)), 40)
        for bad in [self.rows[:-1], self.rows+[self.rows[0]]]:
            with self.assertRaises(ValueError):
                learn.reviewed(self.plan, bad)
        for invalid in ("what", "why", "move", "role", "depends", "count", "skip", "reason", "subject", "duplicate"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rows = copy.deepcopy(self.rows)
                yes = next(r for r in rows if r["points"])
                no = next(r for r in rows if not r["points"])
                if invalid == "skip":
                    yes["skip"] = "丢"
                elif invalid == "reason":
                    no.pop("skip")
                elif invalid == "subject":
                    yes[invalid] = "   "
                elif invalid == "count":
                    yes["points"] *= 3
                elif invalid == "duplicate":
                    yes["points"] *= 2
                else:
                    yes["points"][0][invalid] = ""
                learn.reviewed(self.plan, rows)

    def test_proposal_refs(self):
        spec = self.specs[0]
        points = {k: {"role": spec["post"]} for k in spec["points"]}
        self.assertIn(spec["id"], learn.validate_methods([spec], points))
        for change in ({"status": "在用"}, {"check": "只是陈述"}, {"points": []}, {"terms": [""]},
                       {"id": "xx"}, {"terms": ["A B"]}, {"points": ["b1-L107-2"]}):
            with self.assertRaises(ValueError):
                learn.validate_methods([{**spec, **change}], points)
        with self.assertRaises(ValueError):
            learn.validate_methods([spec, spec], points)
        with self.assertRaises(ValueError):
            learn.validate_methods([spec], {k: {"role": "D1"} for k in spec["points"]})

    def test_multiple_subjects_and_traceability(self):
        c = self.preview.catalog
        self.assertEqual(learn.report(self.preview), read(learn.BASE / "catalog.json"))
        self.assertEqual(len(c["methods"]), len(self.specs))
        refs = {}
        for name, plan in self.rounds.items():
            for row in learn.reviewed(plan, read(learn.BASE / name / "review.json")):
                for i, note in enumerate(row["points"], 1):
                    refs[f"{name}-{row['pic']}-{i}"] = (row["image"], note)
        for m in c["methods"]:
            self.assertNotIn(m["id"], {v["id"] for v in read(DATA / "items.json")})
            for ex in m["examples"]:
                pic, value = refs[ex["ref"]]
                self.assertEqual(ex["pic"], pic)
                self.assertEqual(ex["say"], self.lib[pic]["core"])
                self.assertEqual(ex["see"], value["what"])
                self.assertEqual(ex["move"], value["move"])
                self.assertEqual(ex["reason"], value["why"])
            self.assertEqual(m["status"] == "待验证", m["support"]["subjects"] >= 2)
            self.assertNotIn("terms", m)

    def test_isolation_and_count(self):
        before = Net.isolated()
        trial = self.preview.network()
        self.addCleanup(before.store.close)
        self.addCleanup(trial.store.close)
        self.assertFalse(trial.store.file)
        self.assertEqual(before.links, trial.links)
        self.assertGreater(self.preview.catalog["plain_unverified"], 0)
        self.assertFalse(any(k.startswith("X>") for k in self.preview.catalog["link_observations"]))
        for m in self.preview.catalog["methods"]:
            key = m["id"]
            self.assertNotIn(key, before.conditions.index)
            self.assertIn(key, trial.conditions.index)
            self.assertNotIn(key, before.items)
            self.assertEqual(key in {n["id"] for n in trial.of(m["post"])}, m["status"] == "待验证")
        self.assertEqual(trial.past("example"), [])
        self.assertEqual(len(before.items), 90)
        self.assertEqual(len([k for k in trial.items if trial.status(k) == "在用"]), 100)

    def test_new_posts_need_repeated_gaps(self):
        def row(n, batch, cat):
            return {"image": "x/"+str(n), "gap": "假设无人负责", "gap_why": "独立理由", "batch": batch, "cat": cat}
        enough = [row(i, "b"+str(2+i%2), "类"+str(i%3)) for i in range(5)]
        self.assertEqual(learn.gap_report(enough)[0]["pictures"], 5)
        for few in [enough[:-1], enough[:-1]+[enough[0]], [{**s, "cat": "同类"} for s in enough],
                    [{**s, "batch": "b2"} for s in enough]]:
            self.assertEqual(learn.gap_report(few), [])
        self.assertEqual(self.preview.catalog["gaps"], [])

    def test_probes_offline(self):
        original = Store.__init__

        def blank(store, file=None, *args, **kwargs):
            self.assertIsNone(file)
            return original(store, file, *args, **kwargs)

        with patch.object(Store, "__init__", blank):
            rows = learn.probes(self.preview)
        self.assertEqual(len(rows), 32)
        counts = learn.Counter(v["goal"] for v in rows)
        self.assertTrue(all(n == 2 for n in counts.values()))
        self.assertEqual({k for k in counts if k in self.preview.terms},
                         {m["id"] for m in self.preview.catalog["methods"] if m["status"] == "待验证"})
        for r in rows:
            self.assertEqual(r["goal"] not in r["base"], r["new"])
            self.assertCountEqual(r["text"], r["extra"])
        methods = [m for m in learn.probe_summary(rows) if m["group"] == "旧方法"]
        self.assertGreaterEqual(methods[-1]["top_two"], methods[0]["top_two"])


if __name__ == "__main__":
    unittest.main()
