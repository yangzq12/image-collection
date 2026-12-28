"""第六版仅以手写协议样本测试，不会向服务提交题目或模拟用户投票。"""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from build import read, DATA
from trial import TrialFlow, TrialNet, complete, provide, preference, family
from test_think import fake
from storage import pack

PIC = ("帆布袋的提手还挂在门上，一串钥匙正要离开桌角。", "钥匙齿组成一排街边店铺，门口留出空位。",
       "工匠在修补裂开的钥匙圈，猫用爪子按住滚开的珠子。")
UPDATE = ("一封信从蓝色邮筒缝里探出来。", "橱窗里所有锁孔都向同一处亮起。", "小艇载着一把铜钥匙穿过桥洞。")
TOPIC = "未公开的内部委托，做一张找钥匙的海报。"


def fixture(tasks, *, plain=False, needs=(), scores=None, fail=(), unclear=(), bad=()):
    stage = tasks[0]["stage"]
    if stage == "审题":
        return fake(scores if scores is not None else dict.fromkeys(("D1","D2","D3","D4","D5"), 1), plain)(tasks)
    if any(t["id"]=="product" for t in tasks):
        return {t["id"]:fixture([{**t, "id":"idea"}],needs=needs,bad=bad)["idea"] for t in tasks}
    if tasks[0]["id"] == "idea":
        out = fake({}, needs=needs)(tasks)
        for r in out["idea"]["ideas"]:
            r["picture"] = (UPDATE if stage == "修改" else PIC)[r["path"]-1]
            if r["path"] in bad:
                r.update(ok=False, reason="没有合用的依据")
        return out
    if stage == "盲读":
        return {t["id"]: {"message": "读者看到钥匙", "evidence": "轮廓", "clear": int(t["id"][-1]) not in unclear}
                for t in tasks}
    if stage == "核对":
        ids = [r["no"] for r in json.loads(tasks[0]["input"].split("待核对　")[-1])]
        extra = {"core":"钥匙", "same_core": True, "self_contained": True, "principle_ok": True,
                 "principle_why":"可以说明这个动作"} if "core" in tasks[0]["schema"]["properties"]["rows"]["items"]["properties"] else {}
        return {"gate": {"rows": [{**extra,"no": no, "on_topic": no not in fail, "factual": True,
                                  "readable": True, "why": "核对结果"} for no in ids]}}
    if stage == "优选":
        letters = tasks[0]["schema"]["properties"]["order"]["items"]["properties"]["letter"]["enum"]
        return {"rank": {"order": [{"letter": k, "craft": "可执行", "interest": "有记忆点", "difference": "可辨"}
                                   for k in reversed(letters)]}}
    out = {}
    for t in tasks:
        posts = t["schema"]["properties"]["slots"]["items"]["properties"]["post"]["enum"]
        out[t["id"]] = {"slots": [{"post": p, "item": "", "basis": "按题的要求", "design": "保留钥匙的真实轮廓",
                                   "why": "便于指认"} for p in posts]}
        if t["id"].startswith("I"):
            out[t["id"]].update(picture=(UPDATE if stage == "修改" else PIC)[int(t["id"][-1])-1],
                                line="请认领", confirm="")
    return out


class TrialCheck(unittest.TestCase):
    def setUp(self):
        self.flow = TrialFlow(TrialNet.isolated(), keep=False)
        self.addCleanup(self.flow.store.close)

    def play(self, n=3, profile=None, **options):
        self.stages = []
        def do(tasks):
            self.stages.append(tasks[0]["stage"])
            return fixture(tasks, **options)
        return complete(self.flow, self.flow.open(TOPIC, n, profile=profile), do)

    def test_free_and_different(self):
        x = self.play()
        self.assertEqual(self.stages, ["审题", "创意", "盲读", "核对", "优选"])
        self.assertEqual([family(t["post"]) for t in x["trail"]], ["稳","奇","奇"])
        self.assertTrue(all(not r["元素"] and not r["表现"] for r in x["ideas"]))
        self.assertEqual(len(x["trial"]["order"]),3)
        self.assertEqual(len(x["trial"]["readings"]),3)
        self.assertEqual(len(self.flow.net.items), 96)
        self.assertEqual(len(self.flow.net.of("E5")), 4)
        self.assertEqual(len(self.flow.net.of("P1")), 4)

    def test_requested_only(self):
        for need in [["P1"], ["E5"], ["E1", "P4"], ["E1","P3","E4"]]:
            self.flow = TrialFlow(TrialNet.isolated(), keep=False)
            self.addCleanup(self.flow.store.close)
            result = self.play(n=1, needs=need)
            slots = result["ideas"][0]
            self.assertEqual(set(slots["元素"]) | set(slots["表现"]), set(need))
            self.assertEqual("表现" in self.stages, any(k.startswith("P") for k in need))
            self.assertEqual("元素" in self.stages, any(k.startswith("E") for k in need))

    def test_declines(self):
        x = self.play(bad=[1,2,3])
        self.assertEqual(x["ideas"], [])
        self.assertEqual(len(x["dropped"]),3)
        self.assertNotIn("盲读", self.stages)
        self.assertEqual(self.flow.store.history_size(),0)

    def test_only_revise_failed_and_drop_again(self):
        x = self.play(fail=[2], unclear=[3])
        self.assertEqual(self.stages, ["审题","创意","盲读","核对","修改","盲读","核对","优选"])
        self.assertEqual([t["no"] for t in x["trail"]], [1])
        self.assertEqual([t["no"] for t in x["trial"]["readings"]], [1,2,3,2,3])
        self.assertEqual([v["no"] for v in x["trial"]["order"]], [1])
        self.assertEqual(len(x["dropped"]), 2)
        self.assertTrue(all(p["no"] == 1 for p in self.flow.net.past(self.flow._get(x["session"])["key"])))

    def test_repaired_once(self):
        counter = []
        def writer(tasks):
            if tasks[0]["stage"] == "核对":
                counter.append(1)
            return fixture(tasks, fail=[2] if len(counter) == 1 else [])
        x = complete(self.flow,self.flow.open(TOPIC),writer)
        self.assertEqual([v["创意"]["画面"] for v in x["ideas"]], [PIC[0],UPDATE[1],PIC[2]])
        self.assertEqual(len(x["trial"]["readings"]),4)
        self.assertEqual(len(x["trail"]),3)

    def test_plain(self):
        x = self.play(plain=True, fail=[1])
        self.assertEqual(self.stages, ["审题","信息","盲读","核对","修改","盲读","核对","表现","优选"])
        self.assertEqual(len(x["ideas"]),2)
        self.assertTrue(all(list(v["元素"]) == ["E5"] and list(v["表现"]) == ["P1"] for v in x["ideas"]))
        self.assertTrue(all(t["post"] == "X" for t in x["trail"]))

    def test_blind_boundary(self):
        step = self.flow.open(TOPIC)
        for stage in ["审题","创意"]:
            self.assertEqual(step["stage"],stage)
            step = self.flow.submit(step["session"], fixture(step["tasks"]))
        self.assertNotIn("topic", step)
        self.assertNotIn("内部委托",pack(step))
        self.assertNotIn("岗位",pack(step["tasks"]))
        with patch("llm.ask",return_value={}) as ask:
            provide(step["tasks"])
            self.assertEqual(ask.call_count,3)
            for i, call in enumerate(ask.call_args_list):
                self.assertEqual(json.loads(call.args[2]), {"画面": PIC[i],"图上文字":"一句字"})
        step = self.flow.submit(step["session"], fixture(step["tasks"]))
        answers = fixture(step["tasks"])
        answers["gate"]["rows"][1]["no"]=3
        wrong = self.flow.submit(step["session"], answers)
        self.assertIn("errors",wrong)
        self.assertEqual(self.flow.resume(step["session"]),step)
        step = self.flow.submit(step["session"], fixture(step["tasks"]))
        self.assertEqual(step["stage"],"优选")
        self.assertNotIn("岗位",pack(step["tasks"]))
        answers = fixture(step["tasks"])
        answers["rank"]["order"].pop()
        self.assertIn("errors", self.flow.submit(step["session"],answers))

    def test_zero_filter_and_fallback(self):
        x = self.play(scores={"D1":1,"D2":2,"D4":1})
        self.assertEqual([family(t["post"]) for t in x["trail"]],["稳","奇","稳"])
        self.assertEqual({v["post"] for v in x["trial"]["assignment"]},{"D1","D2","D4"})

    def test_preference_limits(self):
        for bad in [True,[],1,{"steady":True,"fresh":5},{"steady":4},{"steady":1,"fresh":-1}]:
            with self.assertRaises(ValueError):
                preference(bad)
        x=self.play(profile={"steady":4,"fresh":1})
        self.assertEqual([family(t["post"]) for t in x["trail"]],["稳","奇","稳"])

    def test_walkthroughs(self):
        import trial_examples as examples
        current = [examples.replay(read(examples.SOURCE),3),examples.replay(read(examples.INFO),2)]
        self.assertEqual(current, read(examples.DEMO))
        self.assertEqual(len(current[0]["trial"]["readings"]),4)
        self.assertEqual({v["no"] for v in current[0]["trial"]["readings"] if v["revision"]},{3})
        self.assertNotIn("创意",current[1]["sequence"])

    def test_qr_requires_supplied_art(self):
        def writer(tasks):
            rows = fixture(tasks, needs=["E4"])
            if tasks[0]["stage"] == "元素":
                rows["E-1"]["slots"][0]["design"]="海报右下角摆放店方二维码。"
            return rows
        result=complete(self.flow,self.flow.open(TOPIC,1),writer)["ideas"][0]
        self.assertIn("实际试扫",result["发布前核对"])
        self.assertIn("只保留位置",result["制作说明"])
        self.assertNotIn("实际试扫",result["创意"]["主要的一句字"])

    def test_actual_reads(self):
        data = read(DATA.parents[1]/"docs/routing-inputs.json")["reads"]
        for row in data.values():
            a,_ = self.flow.net.choices(row,3,"blank",preference())
            changed=copy.deepcopy(row)
            for f in changed["fit"]:
                if f["score"]:
                    f["score"]=3-f["score"]
            b,_ = self.flow.net.choices(changed,3,"blank",preference())
            self.assertEqual(a,b)
            self.assertEqual([family(v["post"]) for v in a],["说明"]*3 if row["plain"] else ["稳","奇","奇"])
