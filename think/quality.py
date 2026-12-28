"""只查能在程序里确证的问题。能否看懂、逻辑是否成立仍要靠盲选核验。"""

import re
import unicodedata

from preflight import prices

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
    """只比较带单位的量和高风险承诺。构图比例、机位等表现参数不在这里判。"""
    found = set()
    for line in lines:
        found.update(claims(line))
    return sorted(found - claims(topic))


def signature(picture):
    return re.sub(r"[\W_]", "", compact(picture))


def too_close(a, b):
    a, b = signature(a), signature(b)
    if not a or not b:
        return False
    if a == b:
        return True
    if min(len(a), len(b)) < 10:
        return False

    def fragments(s):
        return {s[i : i + 3] for i in range(len(s) - 2)}

    left, right = fragments(a), fragments(b)
    return len(left & right) / min(len(left), len(right)) >= 0.76


def publication_check(read, confirm):
    """在交稿和导出的制作说明中保留核对项，不把它混入广告文案。"""
    notes = [confirm.strip()] if confirm.strip() else []
    if read["kind"] == "公益提醒":
        notes.append(
            "请发布方核对画中每一个行为。若单看画面会把禁止行为或未经核实的替代处置读成建议，"
            "请先改画面，再交付。"
        )
    if read["plain"] and not notes:
        notes.append("发布方需逐条核对原始资料中的适用条件、对应结果和例外。请试走一遍查找或操作过程。")
    return " ".join(notes)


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
