"""一份画面稿从资料到交付。手写交付只用于隔离测试，不调用任何模型。"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import finishing
from flow import Flow, complete, validate
from net import Net
from positions import ELEMENTS, EXPRESSION, NAMES, ORDER, SKIP
from protocol import copy_requirement
from storage import pack

TOPIC = "未公开的内部委托，做一张找钥匙的海报。"
PIC = "帆布袋的提手还挂在门上，一串钥匙正要离开桌角。"
UPDATE = "一封信从蓝色邮筒缝里探出来。"
PHOTO = "绝不能当作公共图库图片"


def example(
    task,
    *,
    plain=False,
    needs=("E1", "E3", "P1", "P2", "P3"),
    agent="D2",
    choices=None,
    picture=PIC,
    line="认领",
    copy="write",
    use_method=True,
):
    role = task["id"]
    props = task["schema"]["properties"]
    if role == "intake":
        return dict(
            subject="钥匙",
            facts=["失物招领"],
            direction="把钥匙作为识别标记",
            visible=[] if "附图数量　0" in task["input"] else [PHOTO],
            unknown=["领取时间"],
            search=["钥匙", "认领"],
        )
    if role == "read":
        return dict(
            kind="通知说明" if plain else "其他",
            use="海报",
            audience="失主",
            message="认领钥匙",
            hard=["以钥匙为主角"],
            copy=copy,
            agent="X" if plain else agent,
            why="失物特征需要清晰呈现。",
        )
    if role == "concept":
        ids = props["item"]["enum"]
        return dict(
            truth="钥匙可以根据轮廓辨认。",
            picture=picture,
            people="E2" in needs,
            setting="E3" in needs,
            graphic="E5" in needs,
            item=ids[-1 if len(ids) == 1 else 1] if use_method else "",
            basis="通过齿口的不同辨认。",
        )
    if role in ("elements", "expression"):
        rows = {}
        for key, value in props.items():
            ids = value["properties"]["agent"]["enum"]
            best = (
                SKIP
                if SKIP in ids and key not in needs
                else key + "-base"
                if key + "-base" in ids
                else ids[0]
            )
            picked = (choices or {}).get(key, best)
            rows[key] = {
                "agent": picked,
                "why": NAMES[key] + ("没有可处理对象" if picked == SKIP else "保持辨识度"),
            }
        return rows
    if role == "compose":
        return dict(
            picture=picture,
            ratio=props["ratio"]["enum"][0],
            avoid="不要多画一把钥匙。",
            references=["按图还原轮廓。"] * props["references"]["maxItems"],
            why="按原要求保留主体。",
        )
    if role == "E4":
        return dict(line=line, picture=picture + "标题已确定。", why="受众能立即知道要做什么。")
    if role in (*ELEMENTS, *EXPRESSION):
        return dict(
            design=NAMES[role] + "的具体决定。",
            picture=picture + NAMES[role] + "已确定。",
            why="以钥匙为主。",
        )
    raise AssertionError(role)


def fixture(tasks, **kw):
    (task,) = tasks
    return {task["id"]: example(task, **kw)}


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.flow = Flow(Net.isolated())
        self.addCleanup(self.flow.store.close)
        self.calls = []

    def walk(self, *, topic=TOPIC, options=None, **kw):
        def do(tasks):
            self.assertEqual(len(tasks), 1)
            self.calls.extend(tasks)
            return fixture(tasks, **kw)

        return complete(self.flow, self.flow.open(topic, **(options or {})), do)

    def test_all_positions_considered_only_one_agent_per_necessary_step(self):
        r = self.walk()
        s = r["story"]
        self.assertEqual(len(r["ideas"]), 1)
        self.assertEqual([v["role"] for v in s["steps"]], list(ORDER))
        self.assertEqual(
            [v["role"] for v in s["steps"] if v["status"] == "done"], [v["id"] for v in self.calls]
        )
        self.assertEqual(len({v["id"] for v in self.calls}), len(self.calls))
        self.assertFalse({"paint", "rank", "gate", "blind", "proof", "fix"} & set(ORDER))
        self.assertNotIn("review", r)
        for step in s["steps"]:
            self.assertTrue(step["selection"]["why"])
            if step["status"] == "skip":
                self.assertTrue(step["why"])
                self.assertEqual(step["changes"], [])
            else:
                self.assertIn(step["selection"]["agent"], step["selection"]["options"])

    def test_steps_replay_and_every_agent_receives_preceding_decisions(self):
        result = self.walk(needs=[*ELEMENTS, *EXPRESSION])
        story = result["story"]
        frame = story["initial"].copy()
        calls = {c["id"]: c for c in self.calls}
        for step in story["steps"]:
            key = step["role"]
            if key not in ("intake", "sources"):
                fields = json.loads(calls[key]["input"].splitlines()[0])["画面稿"]
                self.assertEqual(fields, {story["fields"][k]: v for k, v in frame.items()})
            for delta in step["changes"]:
                field = delta["field"]
                self.assertEqual(frame.get(field, ""), delta["before"])
                self.assertTrue(field == "picture" or field not in frame)
                frame[field] = delta["after"]
        self.assertEqual(frame, story["frame"])
        self.assertEqual(self.flow.resume(result["session"]), result)
        self.assertIsNone(story["current"])

    def test_same_topic_can_reuse_suitable_choices_without_rejection(self):
        one = self.walk()
        self.calls.clear()
        two = self.walk()
        self.assertEqual(one["ideas"][0]["创意"], two["ideas"][0]["创意"])
        self.assertEqual(len(two["ideas"]), 1)
        self.assertIn('"同题上次采用":{"concept":"D2"}', self.calls[1]["input"])

    def test_alternate_agents_different_prompts_one_image(self):
        self.walk(agent="D4", choices={"P1": "P1-read"})
        first = {t["id"]: t for t in self.calls}
        self.calls.clear()
        second = self.walk()
        other = {t["id"]: t for t in self.calls}
        self.assertNotEqual(first["concept"]["rules"], other["concept"]["rules"])
        self.assertNotEqual(first["P1"]["rules"], other["P1"]["rules"])
        self.assertIn("P1-read", first["P1"]["input"])
        self.assertNotIn("P1-read", second["trail"][0]["used_items"])
        self.assertEqual(first["P1"]["choice"]["by"], "expression")

    def test_plain_task_uses_direct_agent_but_same_structure(self):
        text = "咖啡 12 元\n热茶 9 元"
        result = self.walk(
            plain=True,
            copy="literal",
            line=text,
            options={"materials": {"intro": text, "images": [], "products": []}},
        )
        self.assertEqual(result["trail"][0]["post"], "X")
        self.assertEqual(result["story"]["frame"]["E4"], text)
        self.assertEqual(result["story"]["assigned"]["E4"]["agent"]["id"], "E4-original")
        self.assertTrue(result["read"]["plain"])
        self.assertIn("P5", result["trail"][0]["表现"])

    def test_without_copy_does_not_activate_copy_or_font(self):
        result = self.walk(copy="none", needs=[])
        for key in ("E2", "E3", "E5", "E4", "P5", "P2", "P3"):
            self.assertNotIn(key, result["story"]["frame"])
            self.assertIsNone(result["story"]["assigned"][key]["agent"])
        self.assertIn("不另加标题", result["ideas"][0]["制作说明"])
        self.assertEqual(result["ideas"][0]["创意"]["主要的一句字"], "")

    def test_explicit_copy_requirement_shapes_prior_choices(self):
        r = self.flow.open("做一张产品主图，不要添加任何文字。")
        pending = self.flow.submit(r["session"], fixture(r["tasks"]))
        read = pending["tasks"][0]
        fields = read["schema"]["properties"]
        self.assertEqual(fields["copy"]["enum"], ["none"])
        self.assertNotIn("D3", fields["agent"]["enum"])
        rejected = self.flow.submit(r["session"], fixture(pending["tasks"], copy="write"))
        self.assertTrue(rejected["errors"])
        self.assertEqual(rejected["story"], pending["story"])
        done = complete(self.flow, pending, lambda tasks: fixture(tasks, copy="none"))
        for field in ("E4", "P5"):
            self.assertIsNone(done["story"]["assigned"][field]["agent"])
        title = "给这款咖啡做一张店内价签海报，逐行保留原文，不加其他文案"
        original = "NIVO 冷萃咖啡\n单瓶 18 元"
        first = self.flow.open(title, materials={"intro": original, "products": [], "images": []})
        task = self.flow.submit(first["session"], fixture(first["tasks"]))["tasks"][0]
        self.assertEqual(task["schema"]["properties"]["copy"]["enum"], ["literal"])
        for topic in ("不要文字遮挡商品", "不要文案太多", "不用逐字保留", "不要文字，但要保留现有字样"):
            self.assertEqual(copy_requirement({"topic": topic, "materials": {}}), "", topic)

    def test_only_supplied_images_can_be_referenced_before_delivery(self):
        r = self.flow.open(
            "给产品做一张海报",
            materials={"intro": "", "images": ["search-example"], "products": ["one"]},
        )
        for role in ("intake", "read", "concept", "elements", "E1"):
            self.assertEqual(r["tasks"][0]["id"], role)
            if role in ("concept", "E1"):
                for line in (
                    "图 2 的配色",
                    "按参考图二排字",
                    "按第２张照片配色",
                    "参考附件3。",
                    "图2：配色",
                    "Image #2 for layout",
                ):
                    rejected = self.flow.submit(r["session"], fixture(r["tasks"], picture=line))
                    self.assertIn("实际附图为 1 张", rejected["errors"][0])
                    self.assertEqual(rejected["story"], r["story"])
            r = self.flow.submit(r["session"], fixture(r["tasks"]))
        done = complete(self.flow, r, fixture)
        self.assertEqual(len(done["ideas"][0]["制图"]["references"]), 1)
        self.assertIsNone(
            finishing.check_references({"materials": {"products": []}}, "构图三分法，图片3:4")
        )
        self.assertIsNone(
            finishing.check_references({"materials": {"products": ["a"]}}, "图1中的商品。")
        )
        self.assertTrue(finishing.check_references({"materials": {"products": []}}, "按参考图布置主体"))
        for phrase in (
            "参考图形的轮廓",
            "图片 3:4，构图三分法",
            "填满全图三分之二",
            "占全图1/3",
            "底图一角",
            "效果图一张",
        ):
            self.assertIsNone(
                finishing.check_references({"materials": {"products": []}}, phrase), phrase
            )

    def test_copy_line_breaks_are_only_fixed_for_literal_or_multiline(self):
        for text, mode, expected in (
            ("短句介绍", "write", "按版式分行"),
            ("短句介绍", "literal", "逐字逐行保留"),
            ("品名\n价格", "write", "逐字逐行保留"),
        ):
            sheet = finishing.finish(
                {
                    "frame": {"ratio": "3:4", "E4": text},
                    "read": {"copy": mode},
                    "final": {"references": []},
                }
            )
            copy = next(section for section in sheet["sections"] if section["key"] == "copy")
            self.assertIn(expected, copy["title"])
            self.assertEqual(copy["text"], text)

    def test_suitable_method_sorting_and_only_used_count(self):
        r = self.walk(agent="D4", options={"focus": ["C02"]}, choices={"P4": "P4-only"})
        self.assertEqual(set(r["trail"][0]["used_items"]), {"C02", "P4-only"})
        self.assertEqual(r["trail"][0]["checked"], r["trail"][0]["used_items"])
        self.assertNotIn("E2", r["trail"][0]["元素"])
        self.assertTrue(self.flow.feedback(r["ideas"][0]["编号"], True)["changed"])
        self.assertFalse(self.flow.feedback(r["ideas"][0]["编号"], True)["changed"])

    def test_inactive_method_not_eligible_no_forced_attribution(self):
        net = self.flow.net
        for item in [*net.of("P1"), *net.of("D2")]:
            net.override(item["id"], "停用·人工", "仅测试")
        r = self.walk()
        self.assertEqual(r["trail"][0]["used_items"], [])
        self.assertEqual(r["story"]["assigned"]["P1"]["agent"]["id"], "P1-base")
        self.assertEqual(r["story"]["assigned"]["concept"]["agent"]["id"], "D2")

    def test_full_packet_matches_frame_and_cannot_leak_reasons(self):
        r = self.walk(options={"ratio": "4:5"})
        idea = r["ideas"][0]
        self.assertEqual(idea["制图"]["ratio"], "4:5")
        self.assertEqual(idea["制图"]["references"], [])
        sections = idea["制图"]["sections"]
        self.assertEqual(sections[0]["origin"]["kind"], "brief")
        for item in sections[1:]:
            if item["key"] == "limits":
                self.assertNotIn("origin", item)
                continue
            ref = item["origin"]
            step = r["story"]["steps"][ref["step"] - 1]
            self.assertEqual(step["role"], ref["role"])
            change = next(c for c in step["changes"] if c["field"] == ref["field"])
            self.assertEqual(item["text"], change["after"])
        for key in ["picture", *ELEMENTS, *EXPRESSION]:
            if key in r["story"]["frame"]:
                self.assertIn(r["story"]["frame"][key], idea["制作说明"])
        for term in ("领取时间", "内部委托", "检索", "岗位", "Agent", "P1-base", "保持辨识度", "失主"):
            self.assertNotIn(term, idea["制作说明"])

    def test_invalid_topic_or_more_than_one(self):
        for value in (None, 1, True, "", " ", "\x00", "\ude00", "一" * 801):
            with self.assertRaises(ValueError):
                validate(value)
        for n in (None, 2, True, 3, "1"):
            with self.assertRaises(ValueError):
                self.flow.open(TOPIC, n)

    def test_previous_user_data_does_not_cross_topics(self):
        first = self.walk()
        self.calls.clear()
        other = self.walk(topic="另一份私有文案")
        self.assertNotIn(TOPIC, pack(other))
        self.assertNotIn(first["session"], pack(self.calls))
        self.assertNotIn('"concept":"D2"', self.calls[1]["input"])

    def test_attachments_sent_only_to_needed_steps(self):
        r = self.walk(options={"materials": {"intro": "", "images": [], "products": ["one", "two"]}})
        self.assertEqual(
            [t["id"] for t in self.calls if t["photos"]], ["intake", "concept", "E1", "compose"]
        )
        self.assertEqual(len(r["ideas"][0]["制图"]["references"]), 2)
        self.assertIn(PHOTO, r["story"]["frame"]["visible"])
