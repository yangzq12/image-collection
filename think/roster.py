"""可浏览的创作岗位。所有请求模板从实际派工函数生成，示意内容不读取也不写入用户会话。"""

import codex_client
import handoff
import illustrations
import recording
from finishing import PARTS, finish, render
from flow import corrections
from net import DIRECT, LAYERS, SHORT
from team import SEATS, TITLES
from worklog import STAGE_IDS, label, role_id

STAGES = {key: stage for stage, key in STAGE_IDS.items()}
DESCRIPTIONS = {
    "intake": (
        "资料",
        "整理照片和介绍，区分用户确认的事实、看得见的细节与未知项。",
        "每个新题目一次。最多接收三张原始素材，画面建议不作为后续创意的事实。",
        "题目、介绍、画幅与素材",
        "事实清单、外观、待核对项、检索词",
    ),
    "sources": (
        "程序",
        "从站内案例中找出可参考的表达和方法。",
        "以资料岗的前三个非空检索词查找，缺少检索词时使用主体。用户所选案例优先，最多追加三张站内候选，整理至多十二种方法。检索不自动发送图库图片。",
        "资料整理的结果、用户所选案例",
        "参考案例、推荐方法编号",
    ),
    "read": (
        "策划",
        "确定一件要传达的事，判断更适合直接说明还是提出创意。",
        "为在岗的创意岗位逐一判断是否对口。零分不派工。只需说清信息时直接交给图形标注。",
        "题目、画幅、确认资料、外观、未知项、介绍原文",
        "用途、对象、核心信息、限制、分工依据",
    ),
    "blind": (
        "独立检查",
        "站在初次看到画面的人的角度，说清自己看懂了什么。",
        "每个方向独立阅读。只看画面描述和画面上的字。初稿修改后需要再读一次。",
        "该方向的画面和文字",
        "读到的意思、画面依据、是否清楚",
    ),
    "gate": (
        "独立检查",
        "核对读者理解与需求、事实和画面能否对上。",
        "一起检查本轮待核对的方向。误读可退回一次。复核保留原核心，方法不适用时单独取消方法归功。",
        "题目、审题结论、画面、盲读反馈、必要的方法卡与原稿",
        "切题性、事实、可读性、具体依据和要保留的核心",
    ),
    "fix": (
        "编辑",
        "在保留创意核心的前提下，修正引起误读的画面或文案。",
        "只有创意稿未通过初审才参与，独立修改一次。直接说明的稿件退回图形标注。",
        "审题、原稿、误读证据、核对意见与岗位知识",
        "能否修正、新画面与文案、改动说明",
    ),
    "rank": (
        "评选",
        "匿名比较可交付的稿件，指出各自的长处与差异。",
        "只接通过检查的方向。以画面内容确定匿名字母，评选后由程序还原方向，不给评选人作者和历史分数。",
        "需求和按字母排列的画面、文字、制作决定",
        "匿名顺序、专业处理、兴趣点与区别",
    ),
    "compose": (
        "统稿",
        "把一条入选方向写成可还原画面的提示词，并逐张指定原始素材用途。",
        "每条交付方向各执行一次。重新看原始附件，程序保留主文案、指定比例和图序。未选画幅时由本岗建议。",
        "需求、确认资料、画面、文案、制作决定、原始素材",
        "分段制图指令、画幅、逐图要求",
    ),
    "paint": (
        "制作",
        "使用内置生图工具，按选中的提示词和参考图制作一张完整图片。",
        "用户确认，或事先选定推荐稿自动出图时执行。原始素材在前，可选图库参考居中，修改时最后附底图。",
        "制图提示词、按用途排列的图片与本次微调",
        "一张 PNG 原图",
    ),
    "proof": (
        "校对",
        "对照真实成图，核对主体、标记、文字与设计要求。",
        "图片已保存后执行。保留原附件顺序，最后追加待校对成图。校对失败可单独重试。",
        "完整制图要求、原有附件与待核对成图",
        "保留特征、存疑处、可辨文案、下一步建议",
    ),
}
EXTRA = {"paint": "生成图片", "proof": "成图校对", "sources": "检索案例"}
ROUTING = {
    "创意": (
        "审题、候选方法、选定案例的文字观察",
        "画面、主文案、创意依据、点名的制作岗位",
        "排除不对口岗位，优先本题尚未尝试的角度，兼顾指定方法与不同切入方式。每条只交一稿，合计至多点名三个制作岗位。",
    ),
    "元素": (
        "已确认的画面、主文案、点名理由、候选方法",
        "本岗的可执行决定、使用依据",
        "通常只在创意点名时派工，每个方向各自交付一个决定。",
    ),
    "表现": (
        "画面、文字、已定元素、点名理由、候选方法",
        "本岗的具体处理、使用依据",
        "按点名派工，在元素确定后参与，不重写主体和文案。",
    ),
}


def overview(flow):
    net = flow.net

    def additional(key):
        job, owns, route, inputs, outputs = DESCRIPTIONS[key]
        return {
            "id": key,
            "name": EXTRA[key] if key in EXTRA else TITLES[STAGES[key]],
            "job": job,
            "kind": "program" if key == "sources" else "codex",
            "owns": owns,
            "route": route,
            "input": inputs,
            "output": outputs,
            "count": 0,
        }

    def group(layer):
        result = []
        for p in net.posts.values():
            if p["layer"] != layer:
                continue
            inputs, outputs, route = ROUTING[layer]
            key = p["id"]
            if key in ("P1", "E5"):
                route += " 直接说明的稿件固定由图形标注和构图版式完成。"
            if key == "E5":
                route += " 直接说明时本岗也负责主画面，若有误读须重交一次。"
            result.append(
                {
                    **p,
                    "kind": "codex",
                    "route": route,
                    "input": inputs,
                    "output": outputs,
                    "seat": SEATS.get(key, ""),
                    "count": len(net.of(key)),
                }
            )
        return result

    groups = [
        ("整理需求", [additional(k) for k in ("intake", "sources", "read")]),
        ("提出创意", group("创意")),
        ("读懂与核对", [additional(k) for k in ("blind", "gate", "fix")]),
        ("确定元素", group("元素")),
        ("设计表现", group("表现")),
        ("制图与交付", [additional(k) for k in ("rank", "compose", "paint", "proof")]),
    ]
    return {
        "groups": [{"name": name, "roles": rows} for name, rows in groups],
        "agents": sum(r["kind"] == "codex" for _, rows in groups for r in rows),
        "programs": sum(r["kind"] == "program" for _, rows in groups for r in rows),
        "links": len(net.links),
        "methods": sum(r["count"] for _, rows in groups for r in rows),
    }


def _example(flow, key, stage, plain, revised):
    """用可辨认的占位值展示动态部分。方法卡直接从本岗位当前可用项选取。"""
    net = flow.net

    def items(role, layer):
        return [m["id"] for m in net.of(role)[: SHORT[layer]]]

    def slot(role, layer):
        return {
            "post": role,
            "items": items(role, layer),
            "slot": {"design": "〈已定的" + layer + "细节〉"},
        }

    creative = key if key.startswith("D") else "D2"
    main = "X" if plain else creative
    element = key if key.startswith("E") else "E5" if plain else "E1"
    expression = key if key.startswith("P") else "P1"
    methods = [] if plain else items(creative, "创意")
    reader = {"message": "〈读到的意思〉", "evidence": "〈看见的依据〉", "clear": False}
    path = {
        "no": 1,
        "post": main,
        "items": methods,
        "focus": DIRECT[0],
        "reader": reader,
        "idea": {
            "picture": "〈可见画面〉",
            "truth": "〈洞察〉",
            "line": "〈指定文案〉",
            "confirm": "〈待确认事项〉",
            "item": methods[0] if methods else "",
            "needs": [{"post": p, "why": "〈本岗需要决定的内容〉"} for p in (element, expression)],
        },
        "元素": [slot(element, "元素")],
        "表现": [slot(expression, "表现")],
    }
    state = {
        "topic": "〈题目〉",
        "stage": stage,
        "ratio": "3:4",
        "paths": [path],
        "revised": revised,
        "materials": {"products": ["〈商品照〉"], "intro": "〈商品或活动介绍〉", "images": []},
        "focus": [],
        "pool": {layer: [p["id"] for p in net.on(layer)] for layer in LAYERS},
        "sources": [{"selected": True, "title": "〈已选案例〉", "clue": "〈可借鉴的观察〉"}],
        "read": {
            "subject": "〈主体〉",
            "kind": "〈类别〉",
            "use": "〈用途〉",
            "audience": "〈受众〉",
            "message": "〈传达重点〉",
            "hard": "〈限制〉",
            "facts": ["〈事实〉"],
            "plain": plain,
        },
        "history": [
            {
                "no": 1,
                "画面": "〈原稿〉",
                "图上文字": "〈原文案〉",
                "reader": reader,
                "check": {"core": "〈原核心〉", "why": "〈未通过原因〉"},
                "pass": False,
            }
        ],
    }
    if stage != "资料":
        state["intake"] = {
            "facts": ["〈已确认资料〉"],
            "visible": ["〈照片可见细节〉"],
            "unknown": ["〈未知项〉"],
        }
    t = flow.tasks(state)[0]
    if role_id(t) != key:
        raise ValueError("与实际执行岗位不一致")
    title = label(t, net.posts)
    count = int(stage in ("资料", "统稿"))
    request = codex_client.request_fields(title, t["rules"], t["input"], t["schema"], count)
    amended = corrections([t], {t["id"]: "〈原回答〉"}, ["〈需重交的问题〉"])[0]
    correction = amended["rules"][len(t["rules"]) :] or amended["input"][len(t["input"]) :]
    return {"request": request, "repair": correction, "policy": codex_client.policy(False)}


def _production(key, mode):
    products = [] if mode == "仅文字" else ["〈商品照〉"]
    reply = {
        "ratio": "3:4",
        **{k: "〈" + t + "〉" for k, t in PARTS.items()},
        "references": ["〈保留的外观〉"] if products else [],
    }
    draft = finish({"materials": {}}, {"创意": {"主要的一句字": "〈指定文案〉"}}, reply)
    refs = recording.products(products, draft["references"])
    spec = {"sheet": draft, "products": products, "note": ""}
    if mode == "参考与修改":
        label, use = handoff.USES["palette"]
        refs.extend(
            [
                {"kind": "guide", "key": "〈图库图〉", "label": label, "use": use},
                recording.artwork("〈修改底图〉"),
            ]
        )
        spec["note"] = "〈本次调整〉"
    elif mode == "已保存手稿":
        spec.update(sheet=None, instructions="〈根据手稿整理的制图说明〉", ratio="3:4")
    source = render({"sections": handoff.sections(spec, refs)})
    native = codex_client.request_fields("生成图片", "", source, None, len(refs))
    if key == "proof":
        source = illustrations.review_prompt({"prepared": {"request": native}})
        native = codex_client.request_fields(
            "成图校对", illustrations.REVIEW, source, illustrations.CHECK_SCHEMA, len(refs) + 1
        )
    return {"request": native, "policy": codex_client.policy(key == "paint")}


def variants(flow, role):
    key = role["id"]
    if key == "sources":
        return [
            {
                "label": "本地检索",
                "request": {"intake": "〈资料整理输出〉", "images": ["〈所选案例编号〉"]},
                "output": {"sources": "去重的案例及文字观察", "suggested": "优先考虑的方法编号"},
                "policy": {"tools": ["references", "find_methods"], "skills": []},
            }
        ]
    if key in ("paint", "proof"):
        return [
            {"label": variant, **_production(key, variant)}
            for variant in ("附商品照", "参考与修改", "仅文字", "已保存手稿")
        ]
    stage = role["layer"] if "layer" in role else STAGES[key]
    modes = [("标准委托", stage, False, False)]
    if key == "E5":
        modes += [("直接说明", "信息", True, False), ("说明稿修改", "修改", True, True)]
    if key == "gate":
        modes += [
            ("复核", stage, False, True),
            ("说明稿", stage, True, False),
            ("说明稿复核", stage, True, True),
        ]
    if key == "rank":
        modes += [("说明稿", stage, True, False)]
    if key == "compose":
        modes += [("含附加文字", stage, True, False)]
    if key == "P1":
        modes += [("直接说明", stage, True, False)]
    return [
        {"label": name, **_example(flow, key, stage, plain, revised)}
        for name, stage, plain, revised in modes
    ]


def detail(flow, key):
    net = flow.net
    listing = overview(flow)
    role = next((r for g in listing["groups"] for r in g["roles"] if r["id"] == key), None)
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
        if m["post"] == key
    ]
    links = [
        {"from": a, "to": b, "prior": v.get("prior", 0)}
        for pair, v in net.links.items()
        for a, b in [pair.split(">")]
        if key in (a, b)
    ]
    return {"role": role, "variants": variants(flow, role), "cards": cards, "links": links}
