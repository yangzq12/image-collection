"""创作仅以手写协议样本测试，不会向服务提交题目或模拟用户投票。"""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from flow import Flow, complete
from net import Net, family, preference
from runtime import provide
from storage import pack


def fake(fit, plain=False, bad=(), needs=()):
    """假执行方：审题按给定的对口分；创意里 bad 岗位说立不住；其余照格式填。"""

    def do(tasks):
        out = {}
        for t in tasks:
            if t["id"] == "read":
                out["read"] = dict(
                    subject="东西",
                    kind="电商商品图",
                    use="主图",
                    audience="人",
                    message="它很静",
                    facts=["静"],
                    hard="图不出声",
                    plain=plain,
                    fit=[
                        dict(post=p, score=fit.get(p, 0), why="理由")
                        for p in t["schema"]["properties"]["fit"]["items"]["properties"]["post"]["enum"]
                    ],
                )
            elif t["id"] == "idea":
                blocks = t["input"].split("===== 路径 ")[1:]
                ideas = []
                for b in blocks:
                    no = int(b.split(" ")[0])
                    post = b.split("【岗位 ")[1].split(" ")[0]
                    item = b.split("〔")[1].split("〕")[0] if "〔" in b else ""
                    ideas.append(
                        dict(
                            path=no,
                            ok=post not in bad,
                            item=item,
                            basis="适用",
                            confirm="",
                            truth="真相",
                            picture=f"{post} 的画面 {item or no}",
                            line="一句字",
                            needs=[dict(post=n, why="要紧") for n in needs],
                            reason="立不住" if post in bad else "",
                        )
                    )
                out["idea"] = dict(ideas=ideas)
            else:
                posts = t["schema"]["properties"]["slots"]["items"]["properties"]["post"]["enum"]
                out[t["id"]] = dict(
                    slots=[
                        dict(post=p, item=f"{p}-1", basis="适用", design=f"{p} 的决定", why="因为")
                        for p in posts
                    ]
                )
        return out

    return do


PIC = (
    "帆布袋的提手还挂在门上，一串钥匙正要离开桌角。",
    "钥匙齿组成一排街边店铺，门口留出空位。",
    "工匠在修补裂开的钥匙圈，猫用爪子按住滚开的珠子。",
)
UPDATE = (
    "一封信从蓝色邮筒缝里探出来。",
    "橱窗里所有锁孔都向同一处亮起。",
    "小艇载着一把铜钥匙穿过桥洞。",
)
TOPIC = "未公开的内部委托，做一张找钥匙的海报。"


def fixture(tasks, *, plain=False, needs=(), scores=None, fail=(), unclear=(), bad=()):
    stage = tasks[0]["stage"]
    if stage == "审题":
        return fake(
            scores if scores is not None else dict.fromkeys(("D1", "D2", "D3", "D4", "D5"), 1), plain
        )(tasks)
    if any(t["id"] == "product" for t in tasks):
        return {t["id"]: fixture([{**t, "id": "idea"}], needs=needs, bad=bad)["idea"] for t in tasks}
    if tasks[0]["id"] == "idea":
        out = fake({}, needs=needs)(tasks)
        for r in out["idea"]["ideas"]:
            r["picture"] = (UPDATE if stage == "修改" else PIC)[r["path"] - 1]
            if r["path"] in bad:
                r.update(ok=False, reason="没有合用的依据")
        return out
    if stage == "修改" and not plain:
        return {
            t["id"]: {
                "ok": True,
                "picture": UPDATE[int(t["id"][-1]) - 1],
                "line": "认领",
                "note": "补充轮廓",
            }
            for t in tasks
        }
    if stage == "盲读":
        return {
            t["id"]: {
                "message": "读者看到钥匙",
                "evidence": "轮廓",
                "clear": int(t["id"][-1]) not in unclear,
            }
            for t in tasks
        }
    if stage == "核对":
        ids = [r["no"] for r in json.loads(tasks[0]["input"].split("待核对　")[-1])]
        extra = (
            {
                "core": "钥匙",
                "same_core": True,
                "self_contained": True,
                "principle_ok": True,
                "principle_why": "可以说明这个动作",
            }
            if "core" in tasks[0]["schema"]["properties"]["rows"]["items"]["properties"]
            else {}
        )
        return {
            "gate": {
                "rows": [
                    {
                        **extra,
                        "no": no,
                        "on_topic": no not in fail,
                        "factual": True,
                        "readable": True,
                        "why": "核对结果",
                    }
                    for no in ids
                ]
            }
        }
    if stage == "优选":
        letters = tasks[0]["schema"]["properties"]["order"]["items"]["properties"]["letter"]["enum"]
        return {
            "rank": {
                "order": [
                    {"letter": k, "craft": "可执行", "interest": "有记忆点", "difference": "可辨"}
                    for k in reversed(letters)
                ]
            }
        }
    out = {}
    for t in tasks:
        posts = t["schema"]["properties"]["slots"]["items"]["properties"]["post"]["enum"]
        out[t["id"]] = {
            "slots": [
                {
                    "post": p,
                    "item": "",
                    "basis": "按题的要求",
                    "design": "保留钥匙的真实轮廓",
                    "why": "便于指认",
                }
                for p in posts
            ]
        }
        if t["id"].startswith("I"):
            out[t["id"]].update(
                picture=(UPDATE if stage == "修改" else PIC)[int(t["id"][-1]) - 1],
                line="请认领",
                confirm="",
            )
    return out


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.flow = Flow(Net.isolated(), keep=False)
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
        self.assertEqual([family(t["post"]) for t in x["trail"]], ["稳", "奇", "奇"])
        self.assertTrue(all(not r["元素"] and not r["表现"] for r in x["ideas"]))
        self.assertEqual(len(x["review"]["order"]), 3)
        self.assertEqual(len(x["review"]["readings"]), 3)
        self.assertEqual(len(self.flow.net.items), 96)
        self.assertEqual(len(self.flow.net.of("E5")), 4)
        self.assertEqual(len(self.flow.net.of("P1")), 4)

    def test_roles_can_work_without_attributing_inactive_methods(self):
        net = self.flow.net
        for key in list(net.items):
            if net.items[key]["post"] in ("D2", "E3", "P1", "E5"):
                net.override(key, "停用·人工", "测试岗位不依赖候选方法")
        self.assertFalse(net.of("E3"))
        self.assertIn("E3", {p["id"] for p in net.on("元素")})
        result = self.play(n=1, needs=["E3", "P1"], scores={"D2": 2})
        self.assertEqual(len(result["ideas"]), 1)
        route = result["trail"][0]
        self.assertEqual((route["post"], route["元素"], route["表现"]), ("D2", ["E3"], ["P1"]))
        self.assertEqual(route["used_items"], [])
        self.assertEqual(route["checked"], [])
        self.assertEqual(self.play(n=1, needs=["E3", "P1"], scores={"D2": 2})["ideas"], [])
        direct = complete(
            self.flow, self.flow.open("钥匙保管提示牌", 1), lambda tasks: fixture(tasks, plain=True)
        )
        self.assertEqual(direct["trail"][0]["元素"], ["E5"])
        self.assertFalse(direct["trail"][0]["used_items"])

    def test_requested_only(self):
        for need in [["P1"], ["E5"], ["E1", "P4"], ["E1", "P3", "E4"]]:
            self.flow = Flow(Net.isolated(), keep=False)
            self.addCleanup(self.flow.store.close)
            result = self.play(n=1, needs=need)
            slots = result["ideas"][0]
            self.assertEqual(set(slots["元素"]) | set(slots["表现"]), set(need))
            self.assertEqual("表现" in self.stages, any(k.startswith("P") for k in need))
            self.assertEqual("元素" in self.stages, any(k.startswith("E") for k in need))

    def test_declines(self):
        x = self.play(bad=[1, 2, 3])
        self.assertEqual(x["ideas"], [])
        self.assertEqual(len(x["dropped"]), 3)
        self.assertNotIn("盲读", self.stages)
        self.assertEqual(self.flow.store.history_size(), 0)

    def test_only_revise_failed_and_drop_again(self):
        x = self.play(fail=[2], unclear=[3])
        self.assertEqual(self.stages, ["审题", "创意", "盲读", "核对", "修改", "盲读", "核对", "优选"])
        self.assertEqual([t["no"] for t in x["trail"]], [1])
        self.assertEqual([t["no"] for t in x["review"]["readings"]], [1, 2, 3, 2, 3])
        self.assertEqual([v["no"] for v in x["review"]["order"]], [1])
        self.assertEqual(len(x["dropped"]), 2)
        self.assertTrue(
            all(p["no"] == 1 for p in self.flow.net.past(self.flow._get(x["session"])["key"]))
        )

    def test_repaired_once(self):
        counter = []

        def writer(tasks):
            if tasks[0]["stage"] == "核对":
                counter.append(1)
            return fixture(tasks, fail=[2] if len(counter) == 1 else [])

        x = complete(self.flow, self.flow.open(TOPIC), writer)
        self.assertEqual([v["创意"]["画面"] for v in x["ideas"]], [PIC[0], UPDATE[1], PIC[2]])
        self.assertEqual(len(x["review"]["readings"]), 4)
        self.assertEqual(len(x["trail"]), 3)

    def test_plain(self):
        x = self.play(plain=True, fail=[1])
        self.assertEqual(
            self.stages, ["审题", "信息", "盲读", "核对", "修改", "盲读", "核对", "表现", "优选"]
        )
        self.assertEqual(len(x["ideas"]), 2)
        self.assertTrue(all(list(v["元素"]) == ["E5"] and list(v["表现"]) == ["P1"] for v in x["ideas"]))
        self.assertTrue(all(t["post"] == "X" for t in x["trail"]))

    def test_blind_boundary(self):
        step = self.flow.open(TOPIC)
        for stage in ["审题", "创意"]:
            self.assertEqual(step["stage"], stage)
            step = self.flow.submit(step["session"], fixture(step["tasks"]))
        self.assertNotIn("topic", step)
        self.assertNotIn("内部委托", pack(step))
        self.assertNotIn("岗位", pack(step["tasks"]))
        with patch("codex_client.ask", return_value={}) as ask:
            provide(step["tasks"])
            self.assertEqual(ask.call_count, 3)
            for i, call in enumerate(ask.call_args_list):
                self.assertEqual(json.loads(call.args[2]), {"画面": PIC[i], "图上文字": "一句字"})
        step = self.flow.submit(step["session"], fixture(step["tasks"]))
        answers = fixture(step["tasks"])
        answers["gate"]["rows"][1]["no"] = 3
        wrong = self.flow.submit(step["session"], answers)
        self.assertIn("errors", wrong)
        self.assertEqual(self.flow.resume(step["session"]), step)
        step = self.flow.submit(step["session"], fixture(step["tasks"]))
        self.assertEqual(step["stage"], "优选")
        self.assertNotIn("岗位", pack(step["tasks"]))
        answers = fixture(step["tasks"])
        answers["rank"]["order"].pop()
        self.assertIn("errors", self.flow.submit(step["session"], answers))

    def test_zero_filter_and_fallback(self):
        x = self.play(scores={"D1": 1, "D2": 2, "D4": 1})
        self.assertEqual([family(t["post"]) for t in x["trail"]], ["稳", "奇", "稳"])
        self.assertEqual({v["post"] for v in x["review"]["assignment"]}, {"D1", "D2", "D4"})

    def test_preference_limits(self):
        for bad in [
            True,
            [],
            1,
            {"steady": True, "fresh": 5},
            {"steady": 4},
            {"steady": 1, "fresh": -1},
        ]:
            with self.assertRaises(ValueError):
                preference(bad)
        x = self.play(profile={"steady": 4, "fresh": 1})
        self.assertEqual([family(t["post"]) for t in x["trail"]], ["稳", "奇", "稳"])

    def test_qr_requires_supplied_art(self):
        def writer(tasks):
            rows = fixture(tasks, needs=["E4"])
            if tasks[0]["stage"] == "元素":
                rows["E-1"]["slots"][0]["design"] = "海报右下角摆放店方二维码。"
            return rows

        result = complete(self.flow, self.flow.open(TOPIC, 1), writer)["ideas"][0]
        self.assertIn("实际试扫", result["发布前核对"])
        self.assertIn("只保留位置", result["制作说明"])
        self.assertNotIn("实际试扫", result["创意"]["主要的一句字"])
