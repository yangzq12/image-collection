"""岗位任务的结构、原始证据和本轮偏好。"""

import re

from storage import pack

KINDS = ("电商商品图", "商业广告", "公益提醒", "通知说明", "其他")
T = {"type": "string", "maxLength": 500}
B = {"type": "boolean"}


def S(**p):
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def L(x, most):
    return {"type": "array", "items": x, "maxItems": most}


def E(*values):
    return {"type": "string", "enum": list(values)} if values else T


def evidence(s):
    """以文字原件为准。照片中的数字、看图推测与库里的案例不能为产品声明背书。"""
    return "\n".join([s["topic"], s.get("materials", {}).get("intro", "")]).strip()


def copy_requirement(s):
    """只收窄明确的用字要求。题目或当轮调整含例外、冲突时仍由需求岗解释。"""
    adjustment = s["materials"].get("iteration", {}).get("adjustment", "")
    for raw in (adjustment, s["topic"]):
        text = re.sub(r"\s+", "", raw)
        literal = re.search(
            r"逐行(?:照录|保留|抄录)|逐字(?:逐行)?(?:保留|照录|抄录)|原文全保留|照录全文|保留全部原文",
            text,
        )
        none = re.search(
            r"(?:不要|不需要|无需|禁止|不得|不允许|不|无)(?:再|另外|额外)?(?:出现|添加|增加|加上|加|放置|放|含|带|写|印)?"
            r"(?:任何|额外|新增|一切)?(?:文案|文字|字样)(?:$|[。！？,，、；;])"
            r"|(?:^|[。！？,，、])(?:纯图无字|不要字|不加字)(?:$|[。！？,，、])",
            text,
        )
        if (literal and none) or re.search(r"不(?:要|需要|用|必)?(?:逐字|逐行|保留全部原文|照录)", text):
            return ""
        if none and re.search(r"但|除外|除了|只(?:写|放|印|保留)|保留.{0,10}(?:字|标题|文案)", text):
            return ""
        if literal:
            return "literal"
        if none:
            return "none"
    return ""


def brief(s):
    topic = "题目　" + s["topic"]
    if s.get("ratio"):
        topic += "\n成图画幅　" + s["ratio"] + "（宽比高，仅用于构图，不印在画面上）"
    iteration = s.get("materials", {}).get("iteration", {})
    if adjustment := iteration.get("adjustment"):
        topic += "\n本轮画面偏好（用于设计，不作为商品事实或必须印刷的文字）　" + adjustment
        topic += "\n所指的旧稿（仅帮助理解偏好，不提供事实，未要求保留的部分需重新构思）　" + pack(
            iteration["reference"]
        )
    if intake := s.get("intake"):
        topic += "\n用户给出的资料　" + (" / ".join(intake["facts"]) or "无附加信息")
        if intake["visible"]:
            topic += "\n从素材图辨认的外观（以原图为准）　" + " / ".join(intake["visible"])
        if intake["unknown"]:
            topic += "\n未知，不得自行编造　" + " / ".join(intake["unknown"])

    return topic


def task(tid, stage, rules, text, schema):
    return {"id": tid, "stage": stage, "rules": rules, "input": text, "schema": schema}
