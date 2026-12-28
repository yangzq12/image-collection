"""核对文字材料中明确给出的数值与承诺。"""

import re
import unicodedata

from preflight import prices, without_visual_parameters

MEASURES = re.compile(
    r"(?<![\d.])\d+(?:\.\d+)?(?:%|折|千克|公斤|克|毫升|升|厘米|毫米|公里|千米|分贝|"
    r"小时|分钟|毫秒|瓦|寸|年质保|年保修|°c|mah|ml|kg|db|cm|mm|kw|w|g|l|gb|tb)(?![a-z])",
    re.I,
)
AWARDS = re.compile(
    r"(?:国家级|欧盟|美国|权威|官方|国际|专业|有机|食品级)认证|销量第一|全网最低|百分之百|包治百病"
)


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def claims(text):
    s = compact(text)
    money = {f"{amount.normalize():f}元" for _, amount in prices(text)}
    return set(MEASURES.findall(s)) | set(AWARDS.findall(s)) | money


def added_claims(topic, *lines):
    """比较价格、带单位的量和高风险承诺。"""
    found = set()
    for line in lines:
        found.update(claims(line))
    return sorted(found - claims(topic))


def added_visual_claims(topic, *lines):
    return added_claims(topic, *(without_visual_parameters(line) for line in lines))


def production_slots(idea):
    """文案岗逐字交付主文案时只排一次。分行或补充指示有区别时，保留两项。"""
    line = idea["创意"]["主要的一句字"].strip()
    for layer in ("元素", "表现"):
        for key, slot in idea[layer].items():
            if key == "E4" and line and line == slot["决定"].strip():
                continue
            yield slot


def rendering(topic, idea, ratio="", adjustment=""):
    """将已确定的单条方案整理成可交付的文生图说明。只带题目和画面决定。"""
    core = idea["创意"]
    parts = [
        f"原始需求（仅作背景，不作为画面文字）\n{topic}",
        "只制作这一个画面，不拼入其他方案。",
        core["画面"],
    ]
    if adjustment:
        parts.insert(1, "本轮画面偏好（仅用于设计，不是商品事实，不另加文字）\n" + adjustment)
    if idea.get("发布前核对"):
        parts.append("制作前需要核实（不印在画面上）　" + idea["发布前核对"])
        parts.append("资料未齐时预留对应空间，不自行填数，也不印占位字。")
    if core["主要的一句字"]:
        parts.append("画面主文案写作「" + core["主要的一句字"] + "」。")
    for slot in production_slots(idea):
        parts.append(slot["岗位"] + "方面，" + slot["决定"])
    if not core["主要的一句字"] and "E4" not in idea["元素"]:
        parts.append("本图无需额外添加文案。")
    parts.append("只呈现已明确指定的文字。未给出的品牌、数据、认证、折扣和功效不得补造。")
    if ratio:
        parts.insert(0, "成图画幅　" + ratio + "。")
    return "\n".join(parts)
