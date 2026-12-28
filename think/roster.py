"""岗位总览和能逐个查看的 Agent。示意请求来自在线派工函数，不读取真实用户需求。"""

import codex_client
import handoff
import image_api
import team
from flow import corrections
from positions import ELEMENTS, EXPRESSION, NAMES, QUESTIONS, agent, agents, summary

GROUPS = [
    ("理解需求", ("intake", "sources", "read")),
    ("确定画面", ("concept",)),
    ("画面元素", ("elements", *ELEMENTS)),
    ("表现方式", ("expression", *EXPRESSION)),
    ("交付提示词", ("compose",)),
    ("可选第二阶段", ("paint",)),
]
INPUT_OUTPUT = {
    "intake": (
        "原始需求、介绍和用户素材",
        "主体、事实、可见外观、未知项与检索词",
        "按是否附图、是否有介绍选择整理办法。",
    ),
    "sources": (
        "资料整理的结果和指定案例",
        "相关案例及推荐方法",
        "站内检索程序自动执行，结果不会自动加入生图附件。",
    ),
    "read": (
        "已整理的资料和用户的约束",
        "用途、受众、信息、用字边界和一个构思 Agent",
        "根据任务类型和用户素材分配。",
    ),
    "concept": (
        "需求定位、附件和适用方法",
        "一张完整画面的初稿，及其中需要落实的元素",
        "由需求定位岗选择一个切入点，可参考本类最多四种方法。",
    ),
    "elements": (
        "画面初稿、用字要求和各岗候选",
        "五个元素岗位各自的选择和理由",
        "由本次构思决定用信息还是画面关系分工。",
    ),
    "expression": (
        "已落实的元素、文字和各岗候选",
        "六个表现岗位各自的选择和理由",
        "元素确定后再选择表现办法。",
    ),
    "compose": (
        "完整画面稿、用户指定画幅与原始附件",
        "整体画面、画幅、逐张附图用途与避免项",
        "程序把画面稿各字段和附件清单组装为唯一提示词。交付后停止。",
    ),
    "paint": (
        "用户逐项确认的提示词和附件",
        "一张图片",
        "第二阶段单独确认后才会把输入发给 97API，按本站额度计费。",
    ),
}


def variants_for(net, key):
    if key == "paint":
        return [
            agent(
                image_api.MODEL,
                "97API 生图",
                "用户确认提示词、画幅和附件后",
                "纯文字使用文生图接口，有附件使用图片编辑接口。每次请求一张，失败不重试、不更换模型。",
            )
        ]
    return agents(net, key)


def belongs(item, role):
    return item["post"].startswith("D") if role == "concept" else item["post"] == role


def describe(net, key, layer):
    default_route = {
        "E2": "画面中有人或肢体动作时启用。",
        "E3": "有环境或具体道具时启用。",
        "E4": "允许上字时启用。要求照录就锁定原文照录 Agent。",
        "E5": "需要说明关系或指示位置时启用。",
        "P2": "有观看角度和焦点需要确定时启用。",
        "P3": "需要用光线塑造表面或空间时启用。",
        "P5": "已交付文案时启用。",
    }
    route = default_route.get(key, "每张图都要落实此项。")
    inputs, outputs, route = INPUT_OUTPUT.get(
        key,
        (
            "上一岗留下的完整画面稿、选用理由和方法资料" + ("、原始附件" if key == "E1" else ""),
            ("逐字文案" if key == "E4" else NAMES[key] + "决定") + "、依据和更新后的整体画面",
            route,
        ),
    )
    choices = variants_for(net, key)
    return {
        "id": key,
        "name": NAMES[key],
        "layer": layer,
        "kind": "program" if key == "sources" else "api97" if key == "paint" else "codex",
        "owns": QUESTIONS[key],
        "route": route,
        "input": inputs,
        "output": outputs,
        "agents": [summary(a) for a in choices],
        "count": sum(belongs(i, key) and net.status(i["id"]) == "在用" for i in net.items.values()),
    }


def overview(flow):
    net = flow.net
    groups = [
        {"name": layer, "roles": [describe(net, k, layer) for k in roles]} for layer, roles in GROUPS
    ]
    rows = [r for group in groups for r in group["roles"]]
    return {
        "groups": groups,
        "positions": len(rows) - 1,
        "agents": sum(len(r["agents"]) for r in rows if r["kind"] == "codex"),
        "programs": 1,
        "links": len(net.links),
        "methods": sum(r["count"] for r in rows),
    }


def example(net, key, option):
    """用同源规则与结构构造示例。条件变化引起的输入差异以具体交付归档为准。"""
    meta = {"id": option["id"], "label": option["name"], "when": option["when"], "how": option["how"]}
    if key == "sources":
        return {
            **meta,
            "policy": {"tools": ["references", "find_methods"], "skills": []},
            "request": {
                "intake": {"subject": "〈对象〉", "search": ["〈检索词〉"]},
                "images": ["〈站内指定案例〉"] if option["id"] == "pinned" else [],
            },
            "output": {"sources": ["〈相关案例〉"], "suggested": ["〈方法编号〉"]},
        }
    if key == "paint":
        sheet = {"sections": [{"title": "整体画面", "text": "〈已交付的各段提示词〉"}]}
        spec = {"sheet": sheet, "products": [], "ratio": "3:4", "note": ""}
        return {
            **meta,
            **handoff.compose(spec, [], []),
            "editRequest": image_api.request_fields("〈含附件用途的完整提示词〉", "3:4", 1),
            "sizes": image_api.SIZES,
            "maxImages": image_api.MAX_INPUTS,
        }
    sel = option["id"]
    info = sel in ("literal", "information", "print", "X", "E4-original")
    photo = sel in ("photo", "object", "D2") or key == "E1"
    m = {
        "products": ["〈用户原图〉"] if photo else [],
        "images": [],
        "intro": "〈用户介绍〉" if sel != "brief" else "",
    }
    s = {
        "topic": "〈需求〉",
        "materials": m,
        "ratio": "",
        "focus": [],
        "choices": {},
        "frame": {"topic": "〈需求〉"},
        "concept": {"people": True, "setting": True, "graphic": True},
        "read": {"plain": info, "copy": "literal" if info else "write"},
    }
    if key != "intake":
        s["intake"] = {
            "subject": "〈对象〉",
            "search": ["〈品类〉"],
            "facts": ["〈事实〉"],
            "visible": [],
            "unknown": [],
        }
        s["frame"].update(subject="〈对象〉", facts="〈事实〉")
    if key not in ("intake", "read"):
        s["frame"].update(message="〈核心信息〉", copy="逐字保留指定原文" if info else "可拟写")
    if key not in ("intake", "read", "concept"):
        s["frame"]["picture"] = "〈截至上一步的整体画面〉"
    if key == "expression" or key in EXPRESSION or sel == "layout":
        s["frame"].update(E1="〈主体〉", E4="〈文案原文〉")
    work = team.assign(net, s, key, {"agent": option, "why": "〈本次选择依据〉"})
    native = codex_client.request_fields(
        NAMES[key] + " · " + option["name"],
        work["rules"],
        work["input"],
        work["schema"],
        len(m["products"]) if work["photos"] else 0,
    )
    repair = corrections([work], {key: "〈上次回答〉"}, ["〈字段或硬约束问题〉"])[0]["input"][
        len(work["input"]) :
    ]
    return {**meta, "request": native, "policy": codex_client.policy(), "repair": repair}


def detail(flow, key):
    net = flow.net
    role = next((r for g in overview(flow)["groups"] for r in g["roles"] if r["id"] == key), None)
    if not role:
        raise KeyError("没有找到对应岗位")
    cards = [
        {
            **{
                k: v
                for k, v in m.items()
                if k in ("id", "post", "name", "why", "when", "not_when", "how", "check", "examples")
            },
            "status": net.status(m["id"]),
        }
        for m in net.items.values()
        if belongs(m, key)
    ]
    return {
        "role": role,
        "variants": [example(net, key, o) for o in variants_for(net, key)],
        "cards": cards,
        "links": [],
    }
