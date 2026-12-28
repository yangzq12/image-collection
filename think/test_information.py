"""按旧标注的原图编号核对清单，保护已交付的批次。"""
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import information as study
import learn
from build import read, write, DATA


class InfoStudy(unittest.TestCase):
    def test_report(self):
        fixed = study.sample()
        self.assertEqual(fixed, read(study.BASE/"plan.json"))
        self.assertEqual(len(fixed["overlap"]), 9)
        self.assertEqual(fixed["affected"], {"P5-split": ["b3-R19-1"]})
        ids = {r["pic"] for r in fixed["selection"].values()}
        self.assertEqual(len(ids), 36)
        self.assertFalse(ids & (set(study.legacy()) | learn.exclude(DATA)))
        actual = study.compile_info(fixed)
        self.assertEqual(actual, read(study.BASE/"catalog.json"))
        self.assertEqual(actual["counts"]["points"], 28)
        self.assertEqual(actual["counts"]["skipped"], 8)
        self.assertEqual(len(actual["items"]), 6)
        self.assertFalse({i["id"] for i in actual["items"]} & {i["id"] for i in read(DATA/"items.json")})
        same = [v["id"] for v in actual["items"] if v["support"]["cats"] == 1]
        self.assertEqual(same, ["E5-grid"])

    def test_later_samples(self):
        with tempfile.TemporaryDirectory() as home:
            base = Path(home)
            for b in ["b2", "b3"]:
                write(base/b/"plan.json", read(learn.BASE/b/"plan.json"))
            _, rounds = learn.plans(base=base, more=True)
            future = {r["pic"] for r in rounds["b4"]["selection"].values()}
            self.assertFalse(future & set(study.legacy()))
            self.assertFalse(future & {r["pic"] for r in study.sample()["selection"].values()})
