"""把一次自动委托分给独立的岗位。分步手填仍沿用同一套选岗和验收规则。"""

import re

import finishing
from flow import Flow, L, S, T, brief, evidence, task
from quality import added_claims, compact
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
READ = """
图中可见的包装和造型可供设计使用。建议的场景不算已知事实。若没有明确卖点，目标可以只是让人认出并记住这款产品。
资料少的海报也要从主体、名称或形状中找到至少一个可行角度。只有纯查阅或操作型任务才走信息图路径。
未知受众留作未说明，不得将假设包装为客户的承诺。未知和待核对事项不放进 facts。"""
IDEA = """
你只负责标明的这一个方向。优先让观众认出本次主体，尽量用它特有的外形、标记或事实构造一个鲜明的画面。
可以设计想象场景，不能把想象说成已经发生的事实，不虚构功能。资料很少也可以只表达产品名与特征。
若有素材照片，保留可辨认的造型和品牌。除包装外，控制文字量，避免空泛口号。
对需要商品还原、具体字样或构图的海报，点名一到两个关键元素岗与至少一个必要的表现岗，写清具体问题。
画面用不超过一百二十字的完整短句来写。每条依据一两句即可。"""
SEATS = {
    "D1": "从真实的人与日常选择入手，拍一个细微而可信的动作。产品外观只用于识别。",
    "D2": "只拍产品本身、使用动作或现场可验证的物理细节。不要把商标图案放大成背景或道具，不用比喻，不编造功能。",
    "D3": "用大众熟悉的说法或形式与本题发生关系，文字必须有不可替代的作用，避免照搬已有广告语。",
    "D4": "把主体的可见特征变成另一种有明确意义的形象。要有形与意的联系，不只放大图案当装饰。",
    "D5": "让主体参与一件有前因后果、出人意料的小事，一眼看懂反差。不要只做静物陈列。",
}

STUDIO_RULE = """
只做本岗的一个决定，与已给画面和原文一致，保留提供的产品外观。不要新增广告语、人物对白、品牌、数据或功效。
不使用未给出的测量数据，画面比例可用文字说明。输出可直接用于制图的简短指示，无需复述任务。"""
TITLES = {
    "资料": "资料整理",
    "审题": "需求分析",
    "盲读": "独立读者",
    "核对": "事实与表达核对",
    "修改": "画面编辑",
    "优选": "方案评选",
    "统稿": "制图统稿",
    "信息": "图形标注",
}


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
    return task("intake", "资料", INTAKE, source, schema)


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
    if key in ("intake", "read"):
        pending = data["unknown"] if key == "intake" else s["intake"]["unknown"]
        values = separate_facts(data, pending)
        if values["facts"] != data["facts"]:
            return {"facts": values["facts"]}
    elif key.startswith("I-"):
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


class TeamFlow(Flow):
    def tasks(self, s):
        if "materials" not in s:
            return super().tasks(s)
        stage = s["stage"]
        if stage == "资料":
            return [intake(s)]
        if stage == "统稿":
            return [finishing.assign(s, p, self.net.posts) for p in s["paths"]]
        if stage == "创意":
            tasks = []
            for path in s["paths"]:
                single = super().tasks({**s, "paths": [path]})[0]
                no = path["no"]
                single.update(id=f"idea-{no}", path=no, post=path["post"])
                single["rules"] += IDEA + "\n你的切入方式　" + SEATS[path["post"]]
                single["input"] += source_note(s)
                ideas = single["schema"]["properties"]["ideas"]
                ideas["minItems"] = 1
                fields = ideas["items"]["properties"]
                fields["path"] = {"type": "integer", "enum": [no]}
                fields["item"] = {"type": "string", "enum": ["", *path["items"]]}
                tasks.append(single)
            return tasks
        if stage in ("元素", "表现"):
            tasks = []
            for path in s["paths"]:
                for slot in path[stage]:
                    post = slot["post"]
                    single = super().tasks({**s, "paths": [{**path, stage: [slot]}]})[0]
                    single.update(id=single["id"] + "-" + post, path=path["no"], post=post)
                    single["rules"] += STUDIO_RULE
                    singles = single["schema"]["properties"]["slots"]
                    singles["minItems"] = 1
                    singles["items"]["properties"]["item"] = {
                        "type": "string",
                        "enum": ["", *slot["items"]],
                    }
                    tasks.append(single)
            return tasks
        tasks = super().tasks(s)
        for t in tasks:
            if stage == "审题":
                t["rules"] += READ
                if s["materials"]["intro"]:
                    t["input"] += "\n核对用的介绍原文\n" + s["materials"]["intro"]
                fits = t["schema"]["properties"]["fit"]
                fits["minItems"] = fits["maxItems"]
            elif stage in ("信息", "修改", "盲读"):
                t["path"] = int(t["id"].split("-")[-1])
                if t["id"].startswith("I-"):
                    t["post"] = "E5"
            elif stage == "核对":
                t["rules"] += (
                    "\n题目只有海报和商品时，只需确认能认出品类和主体，不要追加受众、卖点或功效要求。"
                )
            elif stage == "优选":
                t["rules"] += "\n只按作品评价，结论务必简明，每项一句。"
        return tasks

    def _apply(self, s, answers):
        stage = s["stage"]
        if "materials" not in s:
            return super()._apply(s, answers)
        answers = {key: {**data, **adjusted_fields(s, key, data)} for key, data in answers.items()}
        if stage == "资料":
            data = answers["intake"]
            if errors := validate_intake(s, data):
                return errors
            s.update(intake=data, stage="审题")
            return []
        if stage == "统稿":
            errors = []
            for p in s["paths"]:
                key = f"compose-{p['no']}"
                reply = answers[key]
                if error := finishing.validate(s, p, reply):
                    errors.append(key + " " + error)
                else:
                    p["composition"] = reply
            if not errors:
                s["stage"] = "完成"
            return errors
        # 各岗独立交付，由程序按原先派工的编号归并。岗位无权更改分工。
        if stage == "创意":
            result = {}
            for path in s["paths"]:
                key = self._packet(path)
                result.setdefault(key, {"ideas": []})["ideas"].extend(
                    answers[f"idea-{path['no']}"]["ideas"]
                )
            answers = result
        elif stage in ("元素", "表现"):
            result = {}
            for key, value in answers.items():
                result.setdefault(key.rsplit("-", 1)[0], {"slots": []})["slots"].extend(value["slots"])
            answers = result
        errors = super()._apply(s, answers)
        if not errors and stage == "优选" and s["paths"]:
            s["stage"] = "统稿"
        if not errors and stage == "审题":
            s["assigned"] = [{k: p[k] for k in ("no", "post", "why", "items")} for p in s["paths"]]
        return errors

    def result(self, s):
        ideas = super().result(s)
        for path, idea in zip(s["paths"], ideas, strict=True):
            if reply := path.get("composition"):
                sheet = finishing.finish(s, idea, reply)
                idea["制图"] = sheet
                idea["制作说明"] = finishing.render(sheet)
        return ideas
