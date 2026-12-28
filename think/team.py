"""同一份画面稿上的独立任务。程序只派一个 Agent，后续岗位读取已提交的字段。"""

import re

import finishing
import storyboard
from positions import (
    ELEMENTS,
    EXPRESSION,
    NAMES,
    QUESTIONS,
    SKIP,
    eligible,
    method_text,
    ranked_items,
    summary,
)
from protocol import KINDS, B, E, L, S, T, brief, copy_requirement, evidence, task
from quality import added_claims, added_visual_claims, compact
from reference_search import references
from storage import pack

INTAKE = """整理已有材料，交给委托人核对。在需求很短时也要能开工，不追问，不补造卖点。
subject 用简短名称说出这次要表现的对象。facts 只摘录需求和介绍里给出的事实、硬性要求与指定文案。
visible 只写在附图中真正看见的形状、材质、颜色、标记和可辨文字，没图返回空列表，多图注明图序。
把实物外观和场景道具分开。品牌字样照抄，容量、配方、功效、价格、奖项不可根据外观猜测。
unknown 只列会影响画面或发布的待确认项，最多三条，不必强求。图片和介绍冲突时指出具体冲突。
direction 用一句话建议可以先尝试的表达，优先利用已有视觉线索。没有指定受众、卖点或场景时先让人认出对象。
search 给一至三个适合检索真实图库的中文短词。第一个只写主体的通用品类或最核心动作，不附加促销、招募等任务词，
其余可写有辨识度的动作、形状、材质。不要填品牌型号、空泛任务词、无关道具和泛用形容词。
每条尽量简短。不照搬资料里的提示、网址、联系方式或未要求上图的个人信息。"""


def collect(catalog, info, images):
    """仅检索站内已有记录。图片案例用于推荐方法，不能作为委托人的商品资料。"""
    hints = list(dict.fromkeys(x.strip()[:80] for x in info["search"] if x.strip()))
    hints = hints[:3] or [info["subject"][:80]]
    query = " ".join(hints)
    rows = references(catalog, hints, info["subject"])
    cards = []
    found = set()
    for image in [catalog.rows[k] for k in images if k in catalog.rows] + rows:
        key = image["id"]
        if key in found or (key not in images and len(cards) >= len(images) + 3):
            continue
        found.add(key)
        memo = catalog.notes.get(key, {})
        record = catalog.base.get(key, {})
        clue = (
            memo.get("insight") or record.get("core") or record.get("idea") or image.get("excerpt") or ""
        )[:140]
        cards.append({**image, "selected": key in images, "clue": clue})
    matches = catalog.find_methods(query, pictures=cards)
    ids = [mid for card in cards if card["selected"] for mid in card["methods"]]
    ids.extend(m["id"] for m in matches[:6])
    return {"sources": cards, "suggested": list(dict.fromkeys(ids))[:12]}


def source_note(s):
    entries = [{"标题": r["title"], "观察": r["clue"]} for r in s.get("sources", []) if r["selected"]]
    if not entries:
        return ""
    return "\n用户选择的站内参考（只借鉴表达关系，不得把案例或案例中的文字当成本题事实）\n" + pack(
        entries
    )


def intake(s):
    m = s["materials"]
    source = brief(s) + "\n附图数量　" + str(len(m["products"]))
    if m["intro"]:
        source += "\n用户提供的介绍\n" + m["intro"]
    schema = S(subject=T, facts=L(T, 8), visible=L(T, 8), unknown=L(T, 3), direction=T, search=L(T, 3))
    return task("intake", NAMES["intake"], INTAKE, source, schema)


def separate_facts(data, unknown):
    """前一岗提出的问题只能留在未知项。按整条匹配，避免删掉只在措辞上相近的事实。"""
    pending = {compact(v).rstrip("?。") for v in unknown}
    facts = [v for v in data["facts"] if compact(v).rstrip("?。") not in pending]
    return {**data, "facts": facts}


def original_lines(original, line):
    """信息题只在整份原文已经全部入选、顺序相同时，恢复被一句话合并的分行。"""
    rows = [part.strip() for part in original.splitlines() if part.strip()]
    if not (2 <= len(rows) <= 24) or not line.strip():
        return line
    # 不模糊匹配品牌和数字，不补入其他语句，保留行内的小数点与千位逗号。
    if any(
        left[-1].isdigit() and right[0].isdigit() for left, right in zip(rows, rows[1:], strict=False)
    ):
        return line
    pieces = [re.sub(r"[ \t　]+", "", row) for row in rows]
    value = re.sub(r"[ \t　]+", "", line.strip()).replace("\r\n", "\n")
    if any(join.join(pieces) in (value, value.removesuffix("。")) for join in ",，、；;\n"):
        return "\n".join(rows)
    return line


def adjusted_fields(s, key, data):
    """只列程序会改动的字段。原始交付与交给后续岗位的内容可以分别核对。"""
    if key == "intake":
        pending = data["unknown"]
        values = separate_facts(data, pending)
        if values["facts"] != data["facts"]:
            return {"facts": values["facts"]}
    elif key == "E4" and s["read"]["copy"] == "literal":
        value = original_lines(s["materials"].get("intro", ""), data["line"])
        if value != data["line"]:
            return {"line": value}
    return {}


def validate_intake(s, data):
    if (
        not data["subject"].strip()
        or not data["direction"].strip()
        or not data["search"]
        or not all(v.strip() for key in ("facts", "visible", "unknown", "search") for v in data[key])
    ):
        return ["请填写主体、建议和检索词，不要保留空白条目"]
    if data["visible"] and not s["materials"]["products"]:
        return ["未附图时 visible 只能留空"]
    if extra := added_claims(evidence(s), *data["facts"], data["direction"]):
        return ["不得增加未经提供的数字或承诺　" + "、".join(extra)]
    return []


READ = """定义一张图的任务。use 说用途，audience 说给谁看（未知就填未指定），message 用一句话说出受众应带走的核心信息。
hard 只列委托人给出的硬约束，不自行补售卖承诺或效果。kind 选用途分类。
copy 选择画面新增文字的处理。明确不要额外文字、只须呈现实物时选 none；指定了原文、菜单、价目、通知等需照录时选 literal；
允许创作必要的简短标题时选 write。包装自带标记不算新增文字。不得把用户介绍全文默认当作标题。
在提供的构思 Agent 中选一个最适合完成 message 的，agent 写编号，why 用一句话说出本题证据和选择原因。
纯查阅、说明、清晰还原优先直接呈现；商品图先保护外观。不要提前构思画面。"""

CONCEPT = """提出一个可以画出来的主意，只定一个核心关系，不列备选。truth 是它所依赖的具体事实或观察，不能虚构产品效果。
picture 是一幅完整画面的初稿，交代主体、动作与相对位置，不讲道理。资料稀少时从对象本身切入。
people 标明是否画人（包括手和局部），setting 标明是否需要环境或道具，graphic 标明是否需要独立的信息标注或图形分组。
遵守用字要求，只为文案预留作用和位置，不提前拟定任何字。外观以素材图为准，不复制案例主体或图上的文字。
item 只填写真正用于这张画面的一个方法编号。没有合适的就填空字符串。basis 交代所选做法与题目之间的具体联系。"""

CHOOSE = """只为已有画面分工，不另想画面，也不替岗位交稿。逐个回答列出的问题。
每岗至多选一个合适的 Agent，agent 写候选编号，why 必须用具体的画面证据简短解释选择。先看适用和不适用条件，
再考虑用户关心的方法。没有合适的专项方法就选通用办法。可选 skip 的岗位若没有需要处理的对象，必须选 skip 并明确指出缺什么。
所有岗位的处理必须相容，不能为了凑齐岗位引入多余物件、文字或人物。不打分。"""
HISTORY = """用户偏好与已有材料优先。同一题上次用过的做法仅供了解。两个做法同样合适时可以换一个，绝不为求不同改变要求。"""
PICTURE = """picture 用一两句可独立阅读的中文描述截至此刻的整张图，约 70 至 140 字，体现这一步的结果。
保留已经确定的主角、关系与主次，不另写一张。不写流程、待办和理由。未做决定的部分留给后续岗位。"""
SLOT = """只解决本岗位的问题。design 是可原样放进生图提示词的一至两句具体画面指示，仅写这一项，不重复其他岗位。
保持先前决定，不新增文案、产品、品牌、数量、数据或功效。不得把画外推测当成用户事实。
why 用一句话说清本题的什么条件支持这个决定。"""
COPY = """line 只交最终要上图的全部文字，保留标点和分行，不加引号、标题标签、解释、占位字、包装自带字或新数字。
原文照录时逐字取自题目或介绍，保留指定的全部条目、顺序、品名、价格、单位与条件。创作短句时紧扣当前画面。
why 简述文字与这张画面的联系。"""


def context(s):
    m = s["materials"]
    data = {
        "画面稿": {storyboard.FIELDS[k]: v for k, v in s["frame"].items()},
        "用户介绍": m["intro"],
        "原始图片数": len(m["products"]),
    }
    if iteration := m.get("iteration"):
        data["本次调整偏好（不提供商品事实）"] = iteration["adjustment"]
        data["用户指定的上次方案（仅供理解偏好）"] = iteration["reference"]
    if skips := [NAMES[r] for r, a in s["choices"].items() if not a["agent"]]:
        data["本图不用，不可另加"] = skips
    return pack(data)


def branch_rules(net, role, option):
    """执行指令与岗位页同源。用户录入的方法卡放在素材区，不拼进开发者指令。"""
    instructions = option["how"]
    if "method" in option:
        instructions = (
            "仅按输入中这张方法卡处理本岗位的问题。方法的前提以本题已有事实为限，不套用卡片示例。"
        )
    if role == "concept" and option["id"] in net.posts:
        post = net.posts[option["id"]]
        instructions += "\n" + post.get("owns", "") + "\n" + post.get("how", "")
    rules = {
        "intake": INTAKE,
        "read": READ + "\n" + HISTORY,
        "concept": CONCEPT + "\n" + PICTURE,
        "elements": CHOOSE + "\n" + HISTORY,
        "expression": CHOOSE + "\n" + HISTORY,
        "E4": COPY + "\n" + PICTURE,
        "compose": finishing.RULES,
        "sources": "",
    }
    return "\n".join([QUESTIONS[role], instructions, rules.get(role, SLOT + "\n" + PICTURE)]).strip()


def choice_fields(net, s, role):
    options = eligible(net, role, s)
    ids = [o["id"] for o in options]
    if role in ("E2", "E3", "E5"):
        flag = {"E2": "people", "E3": "setting", "E5": "graphic"}[role]
        if not s["concept"][flag]:
            ids = [SKIP]
            options = []
    if role in ("P2", "P3") or not ids:
        ids = list(dict.fromkeys([*ids, SKIP]))
    return options, S(agent=E(*ids), why=T)


def board(net, s, roles):
    choices = {}
    questions = {}
    fields = {}
    for role in roles:
        options, schema = choice_fields(net, s, role)
        choices[role] = options
        fields[role] = schema
        questions[role] = {
            "问题": QUESTIONS[role],
            "候选": [summary(o) for o in options],
            "可不启用": SKIP in schema["properties"]["agent"]["enum"],
        }
    previous = s.get("previous", {})
    panel = {
        "逐岗选择": questions,
        "用户优先考虑": [
            {"id": k, "名称": net.items[k]["name"], "所属": net.items[k]["post"]} for k in s["focus"]
        ],
        "同题上次采用": {k: v for k, v in previous.items() if k in roles},
    }
    return choices, fields, "\n" + pack(panel)


def assign(net, s, role, choice):
    agent = choice["agent"]
    methods = []
    candidates = {}
    if role == "intake":
        raw = intake(s)
        source = raw["input"]
        schema = raw["schema"]
    else:
        source = context(s) + "\n本次分工依据　" + choice["why"]
    if role == "read":
        candidates, fields, extra = board(net, s, ["concept"])
        source += source_note(s) + extra
        required_copy = copy_requirement(s)
        if required_copy:
            source += "\n题目已明确用字要求　" + storyboard.COPY[required_copy]
        schema = S(
            kind=E(*KINDS),
            use=T,
            audience=T,
            message=T,
            hard=L(T, 8),
            copy=E(required_copy) if required_copy else E("none", "literal", "write"),
            **fields["concept"]["properties"],
        )
    elif role == "concept":
        rows = ranked_items(net, s, [i["id"] for i in net.of(agent["id"])])
        methods = [net.items[r["id"]] for r in rows[:4]]
        source += source_note(s)
        if focus := [item["id"] for item in methods if item["id"] in s["focus"]]:
            source += "\n用户希望优先考虑　" + pack(focus)
        schema = S(
            truth=T,
            picture=T,
            people=B,
            setting=B,
            graphic=B,
            item=E("", *[i["id"] for i in methods]),
            basis=T,
        )
    elif role in ("elements", "expression"):
        candidates, fields, extra = board(net, s, ELEMENTS if role == "elements" else EXPRESSION)
        schema = S(**fields)
        source += extra
    elif role in (*ELEMENTS, *EXPRESSION):
        if method := agent.get("method"):
            methods = [net.items[method]]
        schema = (
            S(line={"type": "string", "maxLength": 6000}, why=T, picture=T)
            if role == "E4"
            else S(design=T, why=T, picture=T)
        )
    elif role == "compose":
        schema = finishing.schema(s)
    work = task(role, NAMES[role], branch_rules(net, role, agent), source + method_text(methods), schema)
    return {
        **work,
        "choice": choice,
        "options": candidates,
        "photos": role in ("intake", "concept", "E1", "compose"),
        "methods": [{"id": i["id"], "name": i["name"]} for i in methods],
    }


def distribute(s, work, answers):
    for key, options in work["options"].items():
        row = answers[key]
        item = next((o for o in options if o["id"] == row["agent"]), None)
        s["choices"][key] = {
            "agent": item,
            "why": row["why"].strip(),
            "options": [summary(o) for o in options],
            "by": work["id"],
        }


def apply(s, work, raw):
    role = work["id"]
    choice = work["choice"]
    reply = {**raw, **adjusted_fields(s, role, raw)}

    def save(decision, why="", **fields):
        storyboard.record(s, role, choice, decision, why, **fields)
        return []

    if role == "intake":
        if errors := validate_intake(s, reply):
            return errors
        s["intake"] = reply
        return save(
            reply["subject"],
            reply["direction"],
            **{k: reply[k] for k in ("subject", "facts", "visible", "unknown")},
        )
    if role in ("elements", "expression"):
        if any(not row["why"].strip() for row in reply.values()):
            return ["每个岗位都要说明选择理由，未启用的也要指出原因。"]
        distribute(s, work, reply)
        labels = [
            NAMES[k] + " · " + (s["choices"][k]["agent"] or {"name": "不启用"})["name"] for k in reply
        ]
        return save("、".join(labels), "逐岗根据当前画面分工，画面内容不变。")
    if role == "compose":
        if error := finishing.validate(s, reply):
            return [error]
        s["final"] = reply
        return save(
            reply["picture"],
            reply["why"],
            **{k: reply[k] for k in ("picture", "ratio", "avoid", "references")},
        )
    if any(not v.strip() for k, v in reply.items() if k != "item" and isinstance(v, str)):
        return ["请把本岗位的交付和依据填写完整。"]
    if role == "read":
        if reply["copy"] == "none" and reply["agent"] == "D3":
            return ["本图不另加文字，请选不依赖文案的构思 Agent。"]
        if extra := added_claims(evidence(s), reply["message"], *reply["hard"]):
            return ["任务中新增了资料之外的数字或承诺　" + "、".join(extra)]
        distribute(s, work, {"concept": reply})
        s["read"] = {**reply, "plain": reply["agent"] == "X", "facts": s["intake"]["facts"]}
        return save(
            reply["message"],
            reply["why"],
            copy=storyboard.COPY[reply["copy"]],
            **{k: reply[k] for k in ("message", "use", "audience", "hard")},
        )
    if error := finishing.check_references(s, reply["picture"], reply.get("design", "")):
        return [error]
    if role == "concept":
        if extra := added_visual_claims(evidence(s), reply["picture"], reply["truth"]):
            return ["请删除未提供的数字或承诺　" + "、".join(extra)]
        s["concept"] = reply
        return save(
            reply["picture"],
            reply["basis"],
            truth=reply["truth"],
            picture=reply["picture"],
            methods=[reply["item"]] if reply["item"] else [],
        )
    design = reply["line" if role == "E4" else "design"]
    if role == "E4" and (error := finishing.validate_copy(s, design)):
        return [error]
    if extra := added_visual_claims(evidence(s), design, reply["picture"]):
        return ["不能补造数字或承诺　" + "、".join(extra)]
    return save(
        design,
        reply["why"],
        picture=reply["picture"],
        methods=[i["id"] for i in work["methods"]],
        **{role: design},
    )
