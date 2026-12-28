"""把入选画面写成还原式生图输入。统稿补足可见细节，文案原文、图序、指定画幅由程序保留。"""

import re

from flow import E, L, S, T, brief, evidence, rule, task
from preflight import claims, price_labels
from quality import added_claims, compact
from revision import RATIOS
from storage import pack

PARTS = {
    "medium": "画幅与媒介",
    "subject": "主体与标记",
    "layout": "构图与空间",
    "view": "视角与焦点",
    "setting": "场景与细节",
    "light": "光线、色彩与材质",
    "typography": "文字版式",
    "avoid": "特别避免",
}


def assign(s, path, posts):
    count = len(s["materials"]["products"])
    i = path["idea"]
    decisions = [
        {"分工": posts[a["post"]]["name"], "执行": a["slot"]["design"]}
        for layer in ("元素", "表现")
        for a in path.get(layer, [])
    ]
    source = (
        brief(s)
        + "\n本稿原始附件数量　"
        + str(count)
        + "\n已确定的画面\n"
        + pack(
            {
                "画面": i["picture"],
                "主文案原文": i["line"],
                "制作决定": decisions,
                "须核实，不上图": i.get("confirm", ""),
            }
        )
    )
    # 只有需要编排信息或有文案岗时才提取附加原文。决策说明本身永远不直接排印。
    copy = s["read"]["plain"] or any(a["post"] in ("E4", "E5") for a in path.get("元素", []))
    instructions = rule("compose")
    if copy:
        instructions += "\n" + rule("compose-copy")
    schema = S(
        ratio=E(s["ratio"]) if s.get("ratio") else E(*RATIOS[1:]),
        **dict.fromkeys(PARTS, T),
        references=L(T, 3),
        **({"additional": L(T, 24)} if copy else {}),
    )
    return {**task(f"compose-{path['no']}", "统稿", instructions, source, schema), "path": path["no"]}


def validate_copy(s, path, lines):
    original = evidence(s)
    allowed = [s["topic"], *s["intake"]["facts"], path["idea"]["picture"]]
    for a in path.get("元素", []):
        if a["post"] in ("E4", "E5"):
            allowed.extend(re.findall(r'[「“『"]([^」”』"\n]+)[」”』"]', a["slot"]["design"]))
    amounts = {(label, value) for label, value, _ in price_labels(original)}
    originals = set(claims(original))
    primary = path["idea"]["line"]
    seen = {compact(primary), *(compact(line) for line in primary.splitlines())}
    for line in lines:
        if (
            compact(line) in seen
            or not line.strip()
            or re.search(
                "待定|待核|待补|待确认|待提供|待填写|待公布|待通知|请填|占位|线下补|后续补", line
            )
            or not any(line in source for source in allowed)
        ):
            return "additional 只留可以直接排印、能在已给资料中逐字找到的附加原文，不重复主文案。没有就留空。"
        if claims(line).keys() - originals or added_claims(original, line):
            return "additional 不能新增数字、时间、价格或承诺。"
        if amounts and any((label, value) not in amounts for label, value, _ in price_labels(line)):
            return "additional 内的每一项价格都要与原文品名逐一对应。"
        seen.add(compact(line))
    return None


def validate(s, path, reply):
    if reply.get("additional") and (error := validate_copy(s, path, reply["additional"])):
        return error
    n = len(s["materials"]["products"])
    if len(reply["references"]) != n:
        return f"按顺序逐一说明 {n} 张附件用途，不能增减。没有附件请返回空数组。"
    if not all(v.strip() for v in [*(reply[k] for k in PARTS), *reply["references"]]):
        return "每一项都要写出具体画面或明确约束，不能留空。"
    if not n and any(
        re.search(
            r"(?:见|参照|根据|还原|按照|依照|保持)(?:所给|用户)?(?:附件|参考图|原照片|商品原图)",
            reply[k],
        )
        for k in PARTS
    ):
        return "此次没有附图，请完整描述画面，不要引用未提供的参考图。"
    # 相对尺寸要求属于构图参数。排除项不为商品提供事实依据。
    new = added_claims(evidence(s), reply["subject"], reply["setting"], *reply["references"])
    if new:
        return "不得增加未经资料证实的产品参数或承诺　" + "、".join(new)
    return None


def block(key, title, text):
    return {"key": key, "title": title, "text": text.strip()}


def finish(s, idea, reply):
    sections = []
    for key, label in PARTS.items():
        value = reply[key]
        if key == "medium":
            value = reply["ratio"] + "　" + value
        if key == "avoid":
            line = idea["创意"]["主要的一句字"].strip()
            extra = "\n".join(reply.get("additional", []))
            if line:
                sections.append(block("copy", "主文案原文，逐字保留", line))
            if extra:
                sections.append(block("extra", "附加文字原文，逐行保留", extra))
            if not line and not extra:
                sections.append(
                    block("copy", "画面文字", "不另加标题或宣传文案。保留必要的主体标记和已指定的信息。")
                )
        sections.append(block(key, label, value))
    preference = s["materials"].get("iteration", {}).get("adjustment")
    if preference:
        sections.append(block("preference", "本轮偏好，仅用于制图", preference))
    sections.append(
        block(
            "limits",
            "文字与真实性约束",
            "指定的文字与标点必须准确。不得把画幅比例、调整要求、待核对项或说明文字印上图。"
            "未明确的品牌、数字、规格、价格、日期与承诺不补造。禁止占位文字、二维码、签名或额外水印。",
        )
    )
    return {
        "version": 1,
        "ratio": reply["ratio"],
        "sections": sections,
        "references": reply["references"],
    }


def render(sheet):
    return "\n\n".join("【" + b["title"] + "】\n" + b["text"] for b in sheet["sections"])
