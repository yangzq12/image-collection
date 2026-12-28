"""成稿交付的提示是旁注，不能改写四步内容、上版文字或正式成绩。"""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from preflight import claims, shared, with_checks
from quality import added_claims, added_visual_claims, rendering


def draft(text, line="", element="", style=""):
    return {
        "创意": {"画面": text, "主要的一句字": line},
        "元素": {"E4": {"岗位": "文案", "决定": element}},
        "表现": {"P5": {"岗位": "字体", "决定": style}},
        "制作说明": text + line + element + style,
    }


class PreflightTest(unittest.TestCase):
    def equivalent(self, *terms):
        first, *rest = terms
        keys = claims(first).keys()
        self.assertTrue(keys, first)
        for term in rest:
            self.assertEqual(keys, claims(term).keys(), term)

    def test_identical_multiline_copy_printed_once(self):
        line = "周末旧书交换会\n青桐图书馆\n无需报名"
        idea = draft("两本旧书交换", line, line, "左对齐")
        text = rendering("活动海报", idea)
        self.assertEqual(text.count(line), 1)
        self.assertIn("左对齐", text)
        self.assertEqual(idea["元素"]["E4"]["决定"], line)
        for extra in (line + "，末行加粗", line.replace("\n", " "), "主标题放在页顶"):
            self.assertIn("文案方面，" + extra, rendering("活动海报", draft("旧书", line, extra)))
        self.assertIn("无需报名", rendering("旧书", draft("封面", "", line)))

    def test_clock(self):
        self.equivalent("凌晨三点", "03:00", "三点钟", "3点")
        self.equivalent("下午三点半", "15:30", "下午三点三十分")
        self.assertNotEqual(claims("凌晨三点").keys(), claims("下午三点").keys())
        self.assertFalse(claims("这一点，一点点光，留一点。三点透视，3点提醒，25:61"))
        self.assertFalse(claims("转一周，围绕一周。"))

    def test_durations(self):
        self.equivalent("一周", "一礼拜", "七天", "７天", "1个星期")
        self.equivalent("20天", "二十天")
        self.equivalent("30分钟", "1800秒")
        self.equivalent("2年质保", "两年保修")
        self.assertNotEqual(claims("15日").keys(), claims("15天").keys())
        self.assertFalse(claims("同一天开始一天，日历上的第一天。一日三餐。"))

    def test_measures(self):
        self.equivalent("５００ｍＬ", "0.5升", "五百毫升")
        self.equivalent("三千克", "3000g", "3公斤", "３ kg")
        self.equivalent("4km", "四千米", "4000米")
        self.equivalent("４至６公斤", "4-6kg", "4 kg 到 6 kg")
        self.assertNotIn(("克", 3), claims("6GB 配置 3G 网络"))
        self.assertFalse(claims("2Ghz、1mmol、20kgf"))
        self.assertEqual(len(claims("50% 95折 ３２分贝 3000mAh")), 4)

    def test_quotes_and_sources(self):
        idea = draft("一周只充一回", "实测可用二十天", "十年质保，终身免费", "画宽40%，只排「立减30元」")
        report = with_checks({"topic": "进山七天，充一次电", "ideas": [idea]})
        notes = report["preflight"]["drafts"][0]["notes"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(
            notes[0]["quotes"],
            [
                {"text": "二十天", "field": "主要的一句字"},
                {"text": "十年", "field": "文案"},
                {"text": "终身免费", "field": "文案"},
                {"text": "30元", "field": "字体"},
            ],
        )
        self.assertFalse(claims("不写销量第一，不加官方认证"))

    def test_composition_and_lens_are_separate_from_product_claims(self):
        spec = "主体占画面高度约 65%，侧面留白 20%，用 50mm 标准镜头，等效焦距 35 毫米。"
        self.assertFalse(added_visual_claims("咖啡海报", spec))
        doc = {"topic": "咖啡海报", "ideas": [draft(spec)]}
        self.assertFalse(with_checks(doc)["preflight"]["drafts"][0]["notes"])
        self.assertEqual(
            added_visual_claims("咖啡海报", spec + "杯高 80mm，含量 95%。"), ["80mm", "95%"]
        )
        self.assertEqual(
            added_visual_claims("咖啡海报", "保留 20% 的优惠，单杯 30 元。"), ["20%", "30元"]
        )
        self.assertIn("65%", added_claims("上版文字", spec))

    def test_named_prices_match_the_right_item(self):
        self.equivalent("¥20.00", "２０元", "二十块钱", "人民币20", "20 RMB", "CNY 20")
        self.equivalent("¥1,299.00", "1,299元", "1299 元")
        self.assertEqual(added_claims("原价为¥1,299.00", "299 元"), ["299元"])
        self.assertFalse(added_claims("拿铁 ¥20.00", "拿铁 20 元"))
        self.assertEqual(added_claims("拿铁 ¥20", "拿铁 22 RMB"), ["22元"])
        self.assertEqual(added_claims("拿铁 20 元", "拿铁 ￥29.9"), ["29.9元"])
        intro = "美式 16 元，拿铁：20 元，冷萃 22 元。大杯加 3 元。"

        def checks(line, details=intro):
            doc = {"topic": "小店价目表", "ideas": [draft("一张价目表", line)]}
            return with_checks(doc, intro=details)["preflight"]["drafts"][0]["notes"]

        self.assertEqual(checks("冷萃 ¥22 / 拿铁 ￥20 / 美式 16元 / 大杯加 3 元"), [])
        warning = checks("美式 20 元 / 拿铁 16 元 / 冷萃 22 元")
        self.assertEqual(len(warning), 1)
        self.assertEqual(warning[0]["title"], "核对品名和价格")
        self.assertEqual([q["text"] for q in warning[0]["quotes"]], ["美式 20 元", "拿铁 16 元"])
        self.assertEqual(warning[0]["quotes"][0]["original"], "美式 16 元")
        self.assertEqual(checks("拿铁 ¥23")[0]["title"], "对照原始资料")
        self.assertEqual(checks("拿铁 16 元", "美式 16 元，拿铁 16 元，拿铁 20 元"), [])
        self.assertEqual(checks("拿铁 16 元", "美式 16 元，拿铁 16 元"), [])
        self.assertEqual(checks("拿铁（小杯）16 元", "拿铁（小杯）16 元，拿铁（大杯）20 元"), [])
        self.assertEqual(checks("美式 22，拿铁 16"), [])
        self.assertFalse(claims("这是¥符号，配图有 20 个图标"))

    def test_material(self):
        original = {
            "topic": "妈妈年轻时的爱好",
            "ideas": [draft("她在摆弄自己的兴趣物件"), draft("她在把一只紫色的花瓶捏成扁肚小鱼")],
        }
        before = deepcopy(original)
        rows = with_checks(original)["preflight"]["drafts"]
        self.assertEqual(rows[0]["notes"][0]["quotes"][0]["text"], "兴趣物件")
        self.assertFalse(rows[1]["notes"])
        self.assertEqual(original, before)

    def test_comparison(self):
        topic = "户外石英手表"
        self.assertFalse(shared("拿起户外石英手表", "戴上户外石英手表", topic))
        a = draft("门口的闹钟指向六点，爸爸刚起床")
        b = draft("灶台上的闹钟指向六点，孩子刚出门")
        old = "门口的闹钟指向六点，爸爸刚起床"
        older = ["清档"] * 2 + ["不重样"] * 8 + [old]
        rows = with_checks({"topic": topic, "ideas": [a, b]}, older)["preflight"]
        self.assertEqual(rows["previous"], older[-9:])
        self.assertEqual(
            rows["drafts"][0]["overlaps"],
            [
                {"group": "本次", "number": 2, "quotes": ["的闹钟指向六点"]},
                {"group": "旧稿", "number": 9, "quotes": [old]},
            ],
        )
        self.assertEqual(shared("短稿", "短稿", ""), ["短稿"])
        self.assertFalse(shared("甲乙丙，丁戊己", "甲乙丙丁戊己", ""))

    def test_empty_or_incomplete(self):
        for data in ({"done": False}, {"ideas": []}, {"done": False, "ideas": [1]}):
            self.assertIs(with_checks(data), data)

    def test_no_payload_explosion(self):
        obj = {
            "topic": "体验课",
            "ideas": [draft("学会" + "一" * 498, "".join(f"{i}元 " for i in range(100)))] * 3,
        }
        out = with_checks(obj, ["一" * 500] * 9)["preflight"]
        self.assertEqual(out["drafts"][0]["notes"][0]["more"], 94)
        self.assertLess(len(json.dumps(out, ensure_ascii=False).encode()), 25000)


if __name__ == "__main__":
    unittest.main()
