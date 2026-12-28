"""核对跨层检索的分组、逐条依据和运行时隔离。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "think"), str(ROOT / "web")]
from flow import Flow
from lookup_data import DATA, read, rebuild, groups
from lookup_eval import PREP, HELD, version
from lookup_rank import lookup, resources, tokens
from net import Net
from runtime import Runtime
import thinking


class References(unittest.TestCase):
    def setUp(self):
        self.net = Net.isolated()
        self.rt = Runtime(Flow(self.net, keep=False))
        self.addCleanup(self.rt.close)

    def test_group_campaign(self):
        pool = {"a/111": ("给自己一点小小的奖励", " A "),
                "a/112": ("给自己一点小小的奖励！", ""),
                "a/113": ("给自己一点小小的奖励啊", "用于城市居民早餐场景的平面广告"),
                "a/114": ("甲乙丙丁", "用于城市居民早餐场景的平面广告"),
                "b/114": ("丁丙乙甲", None),
                "c/115": ("天气真好", " A ")}
        grouped = groups({p: {"core": c, "purpose": u} for p, (c, u) in pool.items()})
        self.assertEqual(len(set(grouped.values())), 2)
        self.assertEqual(grouped["a/111"], grouped["b/114"])
        self.assertNotEqual(grouped["a/111"], grouped["c/115"])

    def test_frozen_split(self):
        meta, sets = rebuild()
        self.assertEqual(meta["linked"], 1286)
        self.assertEqual([len(sets[t]) for t in ("retrieve","develop","verify","exclude")], [962,134,152,38])
        known = set(resources().references)
        self.assertEqual(known, {r["pic"] for r in sets["retrieve"]})
        self.assertTrue(known.isdisjoint(read(DATA/"exam/holdout.json")))
        self.assertTrue(known.isdisjoint(s["pic"] for k in ("develop","verify","exclude") for s in sets[k]))
        self.assertTrue(all(set(r)=={"core","purpose","methods","pic"} for r in sets["retrieve"]))
        self.assertEqual(version(), read(PREP)["version"])
        self.assertEqual(version(), read(HELD)["version"])
        self.assertEqual(read(HELD)["scored"]["full"]["mix2"]["five"], 63)

    def test_no_write_and_trace(self):
        rt = self.rt
        before = rt.network()
        with patch("runtime.llm._request", side_effect=AssertionError("不得请求写手")):
            q = "静音破壁机，孩子还没醒，爸爸想把早饭做好。"
            output = rt.find_methods(q, 5)
            self.assertEqual(output, rt.find_methods(q, 5))
            self.assertEqual(before, rt.network())
            self.assertFalse(rt.recent()["rows"])
            self.assertEqual(output["evidence"], 962)
            self.assertEqual(len(output["groups"]), 3)
            related = 0
            for group in output["groups"]:
                for row in group["methods"]:
                    self.assertEqual(self.net.posts[row["post"]]["layer"], group["name"])
                    self.assertTrue(row["rule"] or row["matched"] or row["related"] or row["direct"])
                    for term in row["rule"]:
                        self.assertIn(term, q)
                    if row["related"]:
                        related += 1
                        r = row["related"]
                        self.assertIn(row["id"], resources().references[r["pic"]]["methods"])
                        self.assertTrue(set(r["words"]) <= tokens(q))
                        self.assertTrue(set(r["words"]) <= tokens(r["core"]+" "+r["purpose"]))
                        self.assertNotIn("restore_prompt", r)
            self.assertGreater(related, 0)
            chosen = rt.find_methods(q, 2, "创意", True)["groups"][0]
            self.assertEqual(len(chosen["methods"]), 2)
            self.assertTrue(all("静音" in i["rule"] for i in chosen["methods"]))

    def test_exact_status_and_layer(self):
        net = self.net
        for key in ("C50", "C53", "C12", "P5-shape", "E4-guide", "P3-surface"):
            found = lookup(net, key.lower())
            self.assertEqual(found["total"], 1)
            group, = (g for g in found["groups"] if g["methods"])
            self.assertEqual(group["name"], net.posts[net.items[key]["post"]]["layer"])
            self.assertTrue(group["methods"][0]["direct"])
            self.assertEqual(group["methods"][0]["id"], key)
        net.override("C50", "停用·人工", "隔离测试")
        self.assertFalse(lookup(net, "C50")["total"])
        self.assertEqual(lookup(net, "C10", 1, "表现")["total"], 0)
        out = lookup(net, "柔软、静音、主图、演示、对照、标题、触感、光影、字体", 8)
        self.assertEqual(out["total"], len({v["id"] for g in out["groups"] for v in g["methods"]}))
        self.assertTrue(all(g["methods"] for g in out["groups"]))

    def test_missing_and_invalid(self):
        for q in ("需要一张平面广告。", "abczz098iy", "。", "12345", "一根"):
            self.assertEqual(lookup(self.net, q)["total"], 0)
        for args in [(" \r\n",), (["q"],), ("超"*801,), ("x", 0), ("x", True),
                     ("x", 9), ("x", 3, "越界"), ("x", 3, "", "true"), ("xx\ud800",)]:
            with self.assertRaises(ValueError):
                lookup(self.net, *args)
        self.assertIn("find-methods", thinking.POST)
        self.assertFalse(thinking.GET.fullmatch("find-methods"))
        self.assertEqual(thinking.forward("find-methods?topic=xxx", {})[0], 404)


if __name__ == "__main__":
    unittest.main()
