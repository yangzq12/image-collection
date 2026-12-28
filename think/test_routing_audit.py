"""旧题同分次序穷举，拒绝混入新题、跨题票和未交付的假设成绩。"""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import routing_audit as audit


class RoutingTest(unittest.TestCase):
    def test_replay(self):
        result = audit.calculate(audit.read(audit.READS))
        self.assertEqual(result, audit.read(audit.SUMMARY))
        early, dev = result["pilot"], result["dev"]
        self.assertEqual(sum(early["arms"].values()), 358)
        self.assertEqual(sum(early["chosen"].values()), 108)
        self.assertEqual(early["chosen"]["G"], 7)
        self.assertEqual(dev["ties"], 10)
        self.assertEqual(dev["orders"], 120)
        self.assertEqual(sum(dev["last_three"].values()), 120)
        self.assertEqual(dev["posts"]["D5"]["min"], 3)
        self.assertEqual(sum(v["used"] for v in dev["posts"].values()), 30)
        self.assertEqual(sum(v["votes"] for v in dev["posts"].values()) + dev["direct"]["votes"], 19)

    def test_reject_cross_topic(self):
        rows = audit.read(audit.READS)["pilot"]
        rows["picks"][1]["N04"][0] = "N05-01"
        with self.assertRaisesRegex(ValueError, "盲选"):
            audit.pilot(rows)
        rows = audit.read(audit.READS)["reads"]
        rows["H01"] = {}
        with self.assertRaisesRegex(ValueError, "试卷"):
            audit.replay(audit.release(), rows, None)

    def test_no_extra_points_for_ties(self):
        scores = {"D2": 2, "D1": 1, "D5": 1, "D3": 1}
        self.assertEqual(audit.assign(scores, audit.POSTS), ["D2", "D1", "D3"])
        self.assertEqual(audit.assign(scores, audit.POSTS[::-1]), ["D2", "D5", "D3"])
