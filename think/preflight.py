"""交稿前把原句摆在一起。只看已经写出的稿，既不参与派工、评分也不重写正文。"""

import re
import unicodedata
from decimal import Decimal

_DIGITS = "零一二三四五六七八九"
_CN = _DIGITS + "〇两十百千"
_NUM = r"(?:\d{1,8}(?:\.\d{1,4})?|[" + _CN + r"]{1,9})"
_UNITS = {
    "礼拜": "周",
    "星期": "周",
    "个星期": "周",
    "个礼拜": "周",
    "个月": "月",
    "日": "日",
    "钟头": "小时",
    "公斤": "千克",
    "kg": "千克",
    "g": "克",
    "db": "分贝",
    "l": "升",
    "ml": "毫升",
    "km": "公里",
    "千米": "公里",
    "cm": "厘米",
    "mm": "毫米",
    "块钱": "元",
    "小时": "小时",
    "秒": "秒钟",
    "°c": "摄氏度",
    "年": "年",
    "天": "天",
    "折": "折",
    "分钟": "分钟",
    "毫秒": "毫秒",
    "瓦": "瓦",
    "米": "米",
    "mah": "mah",
    "%": "%",
    "万次": "万次",
    "w": "瓦",
}
_CONVERT = {
    "千克": ("克", 1000),
    "公里": ("毫米", 1000000),
    "米": ("毫米", 1000),
    "厘米": ("毫米", 10),
    "升": ("毫升", 1000),
    "周": ("天", 7),
    "小时": ("毫秒", 3600000),
    "分钟": ("毫秒", 60000),
    "秒钟": ("毫秒", 1000),
}
_UNIT = "|".join(sorted(set(_UNITS) | set(_UNITS.values()), key=lambda x: (-len(x), x)))
_VALUE = re.compile(
    rf"(?<![\d.])(?:(?P<low>{_NUM})\s*(?:-|~|—|至|到)\s*)?(?P<n>{_NUM})\s*"
    rf"(?P<unit>{_UNIT})(?![a-z])",
    re.I,
)
_CLOCK = re.compile(
    rf"(?<![\d.])(?P<period>凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|夜里)?"
    rf"(?P<h>{_NUM})(?:点(?P<cn>半|{_NUM}分)?|:(?P<mm>\d\d)(?!\d))"
)
_CLAIM = re.compile(
    r"终身(?:保修|免费|质保)|永久有效|全网最低|(?:销量|全国|行业|全球)第一|"
    r"(?:权威|国家级|专业|官方|食品级|有机)认证|百分之百|无条件退款|绝对安全|零风险"
)
_MATERIAL = re.compile(
    r"某(?:个|一件|件|种|款|样)?(?:物品|物件|道具|产品|工具|东西)|"
    r"(?:兴趣|爱好|日常|代表性|标志性)(?:物品|物件|作品|东西)|"
    r"(?:喜欢|热爱|刚买来)的东西|(?:做|干)(?:自己)?(?:喜欢的事|自己的事)|"
    r"待(?:确认|补充|填写)|[xX]{2,}(?:品牌|产品|元)"
)
_QUOTED = re.compile(r'[「『“"]([^」』”"\n]+)[」』”"]')
_PART = re.compile(r"[\u3400-\u9fff]{5,}|[A-Za-z0-9]{7,}")


# 只核对明确标出金额的条目。编号、无单位的列、图片上的小字都不推断为售价。
_AMOUNT = rf"(?:\d{{1,3}}(?:,\d{{3}}){{1,2}}(?:\.\d{{1,4}})?|{_NUM})"
_PRICE = re.compile(
    rf"(?<![\d.])(?:(?:人民币|¥|RMB|CNY)\s*(?P<symbol>{_AMOUNT})(?:\s*元)?|"
    rf"(?P<amount>{_AMOUNT})\s*(?:元|块钱|RMB|CNY))(?![\d.]\d)",
    re.I,
)
_ITEM = re.compile(
    r'(?:^|[,、。;|/“「『"\n:])\s*(?P<name>[a-zA-Z\u3400-\u9fff][a-zA-Z0-9\u3400-\u9fff·() ]{1,17}?)'
    r"(?:[ \t]*[:·…—-]*)[ \t]*$"
)


def _number(s):
    if s[0].isascii():
        return Decimal(s)
    s = s.replace("两", "二").replace("〇", "零")
    if all(c in _DIGITS for c in s):
        return Decimal("".join(str(_DIGITS.index(c)) for c in s))
    total, digit, last = 0, None, 10000
    for c in s:
        if c in _DIGITS:
            if digit:  # 「一二十」等口语概数不等同于精确数字。
                return None
            digit = _DIGITS.index(c)
        else:
            unit = {"千": 1000, "百": 100, "十": 10}[c]
            if unit >= last or (digit is None and (total or unit != 10)):
                return None
            total, digit, last = total + (digit or 1) * unit, None, unit
    return Decimal(total + (digit or 0))


def _clock_key(match, text):
    h, span = _number(match["h"]), match["period"]
    if h is None or h >= 24 or int(h) != h:
        return None
    cn = match["cn"]
    m = (30 if cn == "半" else _number(cn[:-1])) if cn else int(match["mm"] or "00")
    if m is None or m >= 60:
        return None
    if span in ("下午", "晚上", "傍晚", "夜里") and h < 12:
        h += 12
    if not span and not (match["mm"] or cn or text[match.end() :].startswith("钟")):
        if h == 1 or text[match.end() :].startswith(
            ("点", "建议", "要求", "注意", "提醒", "说明", "透视")
        ):
            return None
    return ("时刻", h * 60 + m)


def prices(text):
    s = unicodedata.normalize("NFKC", text)
    for m in _PRICE.finditer(s):
        value = _number((m["symbol"] or m["amount"]).replace(",", ""))
        if value is not None:
            yield m, value


def price_labels(text):
    for m, value in prices(text):
        # 只比较同名同规格的短条目。不同大小、不同口味及一物多价都交给人核对。
        if label := _ITEM.search(m.string, max(0, m.start() - 36), m.start()):
            name = label["name"].strip()
            if len(name) >= 2:
                yield name.casefold(), value, m.string[label.start("name") : m.end()]


def claims(text):
    """只做同量纲核对。保留出处原文，时间和计量用统一键比对。"""
    result = {}
    s = unicodedata.normalize("NFKC", text)
    for m in _VALUE.finditer(s):
        # 3G/4G/5G 常用作移动通信代际，不推断为重量。
        if m["unit"] == "G" and m["n"] in ("2", "3", "4", "5", "6"):
            continue
        unit = m["unit"].casefold()
        unit = _UNITS.get(unit, unit)
        if unit == "元" and re.search(r"\d,$", s[: m.start()]):
            # 「1,299 元」不能再额外提取一个「299 元」。
            continue
        if unit == "周" and s[: m.start()].endswith(("绕", "转", "环绕", "旋转")):
            continue
        # 「同一天」「每一天」「第一天」「一日三餐」等不自动解读为有效期。
        if unit in ("天", "日", "年", "周", "月") and (
            s[: m.start()].endswith(("每", "同", "第", "这", "那", "开始新", "开始", "结束"))
            or s[m.end() :].startswith(("常", "三餐", "历", "光", "色", "亮", "岁"))
        ):
            continue
        for raw in (m["low"], m["n"]):
            if raw and (n := _number(raw)) is not None:
                name, multiplier = _CONVERT.get(unit, (unit, 1))
                result[(name, n * multiplier)] = m.group()
    for m, value in prices(s):
        result.setdefault(("元", value), m.group())
    for m in _CLOCK.finditer(s):
        if (key := _clock_key(m, s)) is not None:
            result[key] = m.group()
    for m in _CLAIM.finditer(s):
        if not s[: m.start()].endswith(("不写", "避免", "不出现", "不加", "不要", "不印")):
            result[("承诺", m.group())] = m.group()
    return result


# 仅过滤画面描述里有明确制图语境的比例和焦距。上版文字、价格、规格照常核对。
_VISUAL = re.compile(
    r"(?:(?:占据?|占到|占了|留出|预留|保留)(?:整[个张]?)?(?:画面|画布|版面|海报|全图|图幅|图面|图)"
    r"(?:的)?(?:宽度|高度|面积|空间|宽|高)?(?:的)?|(?:画面|画布|版面|海报|全图)(?:宽度|高度|面积|宽|高)(?:的)?|留白)"
    r"(?:约为|大约|约|为)?\s*\d+(?:\.\d+)?\s*%"
    r"|(?:焦距|焦段|等效)(?:约为|约|为)?\s*\d+(?:\.\d+)?\s*(?:mm|毫米)"
    r"|\d+(?:\.\d+)?\s*(?:mm|毫米)\s*(?:的)?(?:标准|中焦|长焦|广角|定焦|等效)?(?:镜头|焦距|焦段)",
    re.I,
)


def without_visual_parameters(text):
    return _VISUAL.sub(" ", unicodedata.normalize("NFKC", text))


def _sources(idea):
    core = idea["创意"]
    for name in ("画面", "主要的一句字", "靠的真相"):
        if core.get(name):
            yield name, without_visual_parameters(core[name]) if name == "画面" else core[name]
    for name, slot in idea.get("元素", {}).items():
        text = slot["决定"]
        yield slot.get("岗位", name), text if name == "E4" else without_visual_parameters(text)
    # 镜头、字号、版面比例都不是产品数据。只有明确引用的上版字样需要再查。
    for name, slot in idea.get("表现", {}).items():
        for q in _QUOTED.findall(slot["决定"]):
            yield slot.get("岗位", name), q


def _notes(given, idea, original_prices):
    refs, objects, switched = {}, {}, {}
    for field, raw in _sources(idea):
        if original_prices:
            for name, value, phrase in price_labels(raw):
                expected = original_prices.get(name)
                if expected and value != expected[0] and ("元", value) in given:
                    switched.setdefault(name, {"field": field, "text": phrase, "original": expected[1]})
        for key, snippet in claims(raw).items():
            if key not in given:
                refs.setdefault(snippet, field)
        if field in ("画面", "主要的一句字"):
            for m in _MATERIAL.finditer(raw):
                objects.setdefault(m.group(), field)
    notes = []
    if switched:
        notes.append(
            {
                "title": "核对品名和价格",
                "advice": "资料里有这个金额，但同名条目的价格不同。请逐项检查品名、规格和对应的金额。",
                "quotes": list(switched.values())[:6],
                "more": max(0, len(switched) - 6),
            }
        )
    for name, hits, advice in (
        (
            "对照原始资料",
            refs,
            "原题里没有直接对应的写法。标明哪些只是场景设定，实际承诺请补来源、适用条件或删去。",
        ),
        (
            "把物件说具体",
            objects,
            "能照这句话准备道具吗？选一件能认出的实物，写清谁正对它做什么。需要实物资料时请先向委托方确认。",
        ),
    ):
        if hits:
            notes.append(
                {
                    "title": name,
                    "quotes": [{"text": t, "field": f} for t, f in list(hits.items())[:6]],
                    "more": max(0, len(hits) - 6),
                    "advice": advice,
                }
            )
    return notes


def shared(left, right, topic):
    """取两段画面出现过、题目里没有的连续短句。不把改写或同义词判为不同画面。"""
    if left.strip() and left.strip() == right.strip():
        return [left.strip()[:36]]
    common = []
    for part in _PART.findall(left):
        size = 7 if part.isascii() else 5
        i = 0
        while i + size <= len(part):
            stop = i + size
            if part[i:stop] not in right:
                i += 1
                continue
            while stop < len(part) and part[i : stop + 1] in right:
                stop += 1
            quote = part[i:stop]
            if quote not in topic and quote not in common:
                common.append(quote)
            i = stop
    return [q[:36] for q in sorted(common, key=len, reverse=True)[:3]]


def with_checks(result, previous=(), *, intro=""):
    """同题旧稿取自当时的避重输入。新反馈、再次写作都不会改变本次对照范围。"""
    if not result.get("done", True) or not result.get("ideas"):
        return result
    topic = result["topic"] + ("\n" + intro if intro else "")
    given = claims(topic)
    prices_by_item = {}
    for name, value, phrase in price_labels(topic):
        prices_by_item.setdefault(name, {})[value] = phrase
    original_prices = {
        name: next(iter(values.items())) for name, values in prices_by_item.items() if len(values) == 1
    }
    ideas = result["ideas"]
    current = [v["创意"]["画面"] for v in ideas]
    older = list(previous)[-9:]
    rows = []
    for i, idea in enumerate(ideas):
        overlaps = []
        for label, pictures in (("本次", current), ("旧稿", older)):
            for j, text in enumerate(pictures):
                if label == "本次" and i == j:
                    continue
                if found := shared(current[i], text, topic):
                    overlaps.append({"group": label, "number": j + 1, "quotes": found})
        rows.append({"notes": _notes(given, idea, original_prices), "overlaps": overlaps})
    return {**result, "preflight": {"drafts": rows, "previous": older}}
