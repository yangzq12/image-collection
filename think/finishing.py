"""同一份画面稿直接组装为还原式提示词。原图、图序和逐字文案不交给统稿重写。"""

import re

from positions import ELEMENTS, EXPRESSION, NAMES
from preflight import claims, price_labels
from protocol import E, L, S, T, evidence
from quality import added_claims, added_visual_claims
from revision import RATIOS

RULES = """只为已确定的这一幅图统稿，不能改变画面关系，也不另创方案。
picture 直接描述能看得到的整张画面，交代主角、空间层次、动作与气氛，约 80 至 160 字。与前面各项决定保持一致。
已落实的主体、元素、表现、排版和文案原文将由程序逐项附在后面，不在概述中逐条重复，不改写文案或补字。
ratio 遵守指定宽高比，没有指定时以构图需要为准。avoid 只写本张图容易画错的地方，禁止添加新事实或占位字。
references 按用户所附素材的顺序，每图一句交代它提供的外观依据、应保留的特征或可借鉴之处。
同一物品的多个角度不代表多个实物。图库检索结果不属于附件，无图就返回空数组，正文不提虚构的参考图。
why 给用户一句可核查的交付说明，不写入提示词。"""

PARTS = {
    "ratio": ("ratio", "画幅，宽比高"),
    "P6": ("medium", "媒介与质感"),
    "picture": ("picture", "整体画面"),
    "E1": ("subject", "主体与标记"),
    "E2": ("people", "人物与动作"),
    "E3": ("setting", "环境与道具"),
    "E5": ("graphic", "图形与标注"),
    "P1": ("layout", "构图与空间"),
    "P2": ("view", "视角与焦点"),
    "P3": ("light", "光线与阴影"),
    "P4": ("palette", "色彩"),
    "P5": ("typography", "文字排版"),
    "E4": ("copy", "画面文字原文，逐字逐行保留"),
    "avoid": ("avoid", "特别避免"),
}


def schema(s):
    count = len(s["materials"]["products"])
    return S(
        picture=T,
        ratio=E(s["ratio"]) if s.get("ratio") else E(*RATIOS[1:]),
        avoid=T,
        references={**L(T, count), "minItems": count},
        why=T,
    )


def validate_copy(s, line):
    original = evidence(s)
    if re.search("待定|待核|待补|待确认|待提供|待填写|待公布|待通知|请填|占位|线下补|后续补", line):
        return "line 只留已确定的画面文字，不能包含待填写的内容。"
    if claims(line).keys() - claims(original).keys() or added_claims(original, line):
        return "文案不能补造日期、价格、参数或承诺。"
    amounts = {(label, value) for label, value, _ in price_labels(original)}
    if amounts and any((label, value) not in amounts for label, value, _ in price_labels(line)):
        return "请保持品名和价格的原始对应关系。"
    if s["read"]["copy"] == "literal":
        lines = [v.strip() for v in line.splitlines() if v.strip()]
        intro = s["materials"]["intro"].strip()
        if any(v not in original for v in lines):
            return "请逐字照录指定原文，行内标点、空格和价格必须一致。"
        rows = [v.strip() for v in intro.splitlines() if v.strip()]
        if rows and (
            all(any(price_labels(row)) for row in rows)
            or re.search("全文|全部原文|原文全保留|逐行照录|逐行保留|逐字逐行", s["topic"])
        ):
            if rows != lines:
                return "请按介绍原有的顺序逐行保留全部条目，不增删或合并。"
    return None


# 文案原文可以合法包含“图 2”。只检查岗位写的画面指示。
_ORDINAL = r"[0-9０-９]+|[一二三四五六七八九十]"
# “构图三分法”“图一角”和“图片 3:4”不是附件编号。冒号后是说明文字时仍须核对图序。
_IMAGE_NUMBER = re.compile(
    rf"(?:附件|参考图|附图|图片|素材图?|照片|(?<![构地意])图|(?<![a-z])(?:image|photo|attachment)\b)"
    rf"\s*(?:第|[#＃])?\s*({_ORDINAL})"
    r"(?![0-9０-９一二三四五六七八九十]|[比：:/／]\s*\d|[%％]|分[法之]|角|侧|半|部分|片|组|张)"
    rf"|第\s*({_ORDINAL})\s*张(?:图|照片|素材|附件)",
    re.I,
)
_UNPROVIDED = re.compile(r"参照附件|参考图(?![形标案表层])|所附照片|商品原图|素材照|用户上传的图片")


def check_references(s, *lines):
    count = len(s["materials"]["products"])
    for line in lines:
        if not count and _UNPROVIDED.search(line):
            return "此次没有附图，请完整描述画面，不能引用未提供的参考图。"
        for match in _IMAGE_NUMBER.finditer(line):
            value = match.group(1) or match.group(2)
            index = int(value) if value.isdecimal() else "〇一二三四五六七八九十".index(value)
            if not 1 <= index <= count:
                return f"实际附图为 {count} 张，请勿引用不存在的第 {index} 张图。图库检索不增加附件。"
    return None


def validate(s, reply):
    n = len(s["materials"]["products"])
    if len(reply["references"]) != n:
        return f"按顺序逐一说明 {n} 张附件用途，不能增减。没有附件请返回空数组。"
    if not all(
        v.strip() for v in (reply["picture"], reply["avoid"], reply["why"], *reply["references"])
    ):
        return "请写出具体画面、注意事项与每张附图的用途。"
    if error := check_references(s, reply["picture"], reply["avoid"], *reply["references"]):
        return error
    if extra := added_visual_claims(evidence(s), reply["picture"], *reply["references"]):
        return "请删除未提供的参数或承诺　" + "、".join(extra)
    return None


def block(key, title, text):
    return {"key": key, "title": title, "text": text.strip()}


def attach_origins(story, sections):
    """按实际写入记录回指提示词字段。固定说明及用户后加的要求没有虚构的岗位。"""
    latest = {}
    for index, step in enumerate(story.get("steps", []), 1):
        for change in step["changes"]:
            latest[change["field"]] = (index, step["role"], change["after"])
    fields = {key: field for field, (key, _) in PARTS.items()}
    for section in sections:
        field = fields.get(section["key"])
        if not field:
            continue
        if field in story.get("initial", {}) and story["initial"][field] == section["text"]:
            section["origin"] = {"field": field, "kind": "brief"}
            continue
        implicit = field == "E4" and field not in latest
        if implicit:
            field = "copy"
        if field in latest:
            index, role, value = latest[field]
            if value == section["text"] or implicit and value == "不另加文字":
                section["origin"] = {"kind": "step", "step": index, "role": role, "field": field}
    return sections


def finish(s):
    frame = s["frame"]
    sections = []
    for field, (key, label) in PARTS.items():
        if (
            field == "E4"
            and "\n" not in frame.get("E4", "")
            and s.get("read", {}).get("copy") != "literal"
        ):
            label = "画面文字原文，逐字保留，按版式分行"
        if field in frame:
            sections.append(block(key, label, frame[field]))
        elif field == "E4":
            sections.append(
                block(key, "画面文字", "不另加标题、宣传文案或说明字。只保留指定的主体原有标记。")
            )
    sections.append(
        block(
            "limits",
            "文字与真实性约束",
            "指定的文字与标点必须准确。不得把比例、制图说明或待确认项印上图。"
            "未明确的品牌、数字、规格、价格、日期与承诺不补造。禁止占位文字、二维码、签名或额外水印。",
        )
    )
    return {
        "version": 2,
        "ratio": frame["ratio"],
        "sections": attach_origins(s.get("story", {}), sections),
        "references": s["final"]["references"],
    }


def render(sheet):
    return "\n\n".join("【" + b["title"] + "】\n" + b["text"] for b in sheet["sections"])


def delivery(s):
    sheet = finish(s)
    frame = s["frame"]
    steps = {step["role"]: step for step in s["story"]["steps"] if step["status"] == "done"}
    picked = steps["concept"]["selection"]["agent"]

    def slots(codes):
        return {
            code: {
                "岗位": NAMES[code],
                "决定": frame[code],
                "为什么": steps[code]["why"],
                "Agent": steps[code]["selection"]["agent"]["name"],
            }
            for code in codes
            if code in steps
        }

    return {
        "编号": s["id"] + "-1",
        "创意": {
            "岗位": picked["name"],
            "靠的真相": frame["truth"],
            "画面": frame["picture"],
            "主要的一句字": frame.get("E4", ""),
            "思路": steps["concept"]["why"],
        },
        "元素": slots(ELEMENTS),
        "表现": slots(EXPRESSION),
        "发布前核对": frame.get("unknown", ""),
        "制图": sheet,
        "制作说明": render(sheet),
    }


def trail(s):
    used = [step for step in s["story"]["steps"] if step["status"] == "done"]
    agents = {step["role"]: step["selection"]["agent"]["id"] for step in used}
    methods = [item for step in used for item in step["methods"]]
    return {
        "no": 1,
        "post": agents["concept"],
        "agents": agents,
        "item": s["concept"]["item"],
        "picture": s["frame"]["picture"],
        "元素": [r for r in ELEMENTS if r in agents],
        "表现": [r for r in EXPRESSION if r in agents],
        "used_items": methods,
        "checked": methods,
    }
