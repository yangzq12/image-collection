"""四步任务由程序组织和验收。可交给外接智能体填写，也可交给 97API。"""
from pathlib import Path
import re
import secrets
import time

import jsonschema

from net import LAYERS, Net, topic_key
from quality import added_claims, publication_check, rendering, too_close
from storage import pack

RULES = Path(__file__).parent / "rules"
STAGES = ("审题", "创意", "元素", "表现", "完成")
KINDS = ("电商商品图", "商业广告", "公益提醒", "通知说明", "其他")
PLAIN = {"id": "X", "layer": "创意", "name": "直说", "job": "信息设计",
         "owns": "读者能找对信息，能分清条件，能照着执行。",
         "how": "在指定的侧重点下直接说清要求。给定的事实、顺序和限制都要准确，缺的数据在适用判断里提醒制作前核对，不写进画面文案。"}
T = {"type": "string", "maxLength": 500}
B = {"type": "boolean"}


def S(**p):
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def L(x, most):
    return {"type": "array", "items": x, "maxItems": most}


def E(*values):
    return {"type": "string", "enum": list(values)} if values else T


def rule(name):
    return (RULES / f"{name}.md").read_text().strip()


def validate(topic, n=3, key=None):
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("请写一句想做什么图、想让谁明白什么")
    if not 1 <= len(topic.strip()) <= 800:
        raise ValueError("题目请控制在 800 个字以内")
    if type(n) is not int or not 1 <= n <= 3:
        raise ValueError("一次可写 1 至 3 条思路")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[\w.-]{1,64}", key)):
        raise ValueError("历史分组须为 1 至 64 个字母、数字、汉字或 ._-")
    return " ".join(topic.split())


def normalize_item(row):
    """接受模型随编号保留的一对方括号。去掉后仍须属于这个岗位。"""
    raw = row["item"].strip()
    if raw[:1] + raw[-1:] in {"〔〕", "[]", "［］", "【】"}:
        code = raw[1:-1].strip()
        if re.fullmatch(r"[A-Za-z0-9-]+", code):
            raw = code
    return {**row, "item": raw}


def task(tid, stage, rules, text, schema):
    return {"id": tid, "stage": stage, "rules": rules, "input": text, "schema": schema}


class Flow:
    def __init__(self, net=None, keep=True):
        self.net = net or (Net() if keep else Net.isolated())
        if not keep and self.net.store.file:
            raise ValueError("临时流程请使用 Net.isolated()")
        self.store = self.net.store

    def post_text(self, pid, items):
        p = PLAIN if pid == "X" else self.net.posts[pid]
        out = [f"【岗位 {pid} {p['name']}（{p['job']}）】", f"定位　{p['owns']}", f"怎么想　{p['how']}"]
        if items:
            out.append("知识（按顺序看）")
        for n, iid in enumerate(items, 1):
            i = self.net.items[iid]
            out.extend([f"{n}. 〔{iid}〕{i['name']}", f"   道理　{i['why']}"])
            for key, label in (("check", "先问"), ("how", "做法"), ("when", "适合"), ("not_when", "别用")):
                if i.get(key):
                    out.append(f"   {label}　{i[key]}")
            for e in i.get("examples", [])[:2]:
                out.append("   例子　" + (f"想说「{e['say'].rstrip('。')}」→ " if e.get("say") else "") + e["see"])
        return "\n".join(out)

    def roster(self, ids):
        return "\n".join(f"- {p['id']} {p['name']}（{p['job']}）　{p['owns']}"
                         for pid in ids for p in [self.net.posts[pid]])

    def read_text(self, s):
        r = s["read"]
        return "\n".join([f"题目　{s['topic']}", "审题", f"- 主角　{r['subject']}（{r['kind']}）",
                          f"- 用在哪　{r['use']}　给谁看　{r['audience']}", f"- 要说的一件事　{r['message']}",
                          "- 题目给的事实　" + (" / ".join(r["facts"]) or "无"), f"- 难处　{r['hard']}"])

    def idea_text(self, path):
        i = path["idea"]
        prompt = "\n".join([f"这条思路的主意（来自 {path['post']}）", f"- 靠的真相　{i['truth']}",
                          f"- 画面　{i['picture']}", f"- 主要的一句字　{i['line'] or '（无）'}"])

        if i.get("confirm"):
            prompt += ("\n- 发布前由制作方核对，以下话不入画　" + i["confirm"]
                       + "\n- 给制作方的是资料到齐后的成稿设计。写出什么资料以什么形态落到哪里，"
                         "让读者能查到、看懂并用对。不猜实际数值或规则，不把空栏和核对说明当作成图。")
        return prompt

    def tasks(self, s):
        stage, pool = s["stage"], s["pool"]
        if stage == "审题":
            ids = pool["创意"]
            fit = S(post=E(*ids), score={"type": "integer", "enum": [0, 1, 2]}, why=T)
            schema = S(subject=T, kind=E(*KINDS), use=T, audience=T, message=T, facts=L(T, 6),
                       hard=T, plain=B, fit=L(fit, len(ids)))
            rules = rule("read").replace("{岗位表}", self.roster(ids))
            return [task("read", stage, rules, f"题目　{s['topic']}", schema)]
        if stage == "创意":
            lower = pool["元素"] + pool["表现"]
            need = L(S(post=E(*lower), why=T), min(len(lower), 3))
            atom = S(path={"type": "integer"}, ok=B, item=T, basis=T, confirm=T, truth=T, picture=T, line=T,
                     needs=need, reason=T)
            schema = S(ideas=L(atom, len(s["paths"])))
            parts = [self.read_text(s), ""]
            for p in s["paths"]:
                parts.extend([f"===== 路径 {p['no']} =====", self.post_text(p["post"], p["items"])])
                if p.get("focus"):
                    parts.append("直说的侧重点　" + p["focus"])
                if p.get("allow_free") is False:
                    parts.append("同题已经凭岗位自由发挥过。此次没有知识适用时请放弃此路。")
                parts.append("")
            if s.get("previous"):
                parts.extend([
                    "这是同题复问。以下旧稿只用于避重，既不是事实，也不是可照抄的范例。",
                    "这次每一条都要让人能另画一幅图。把所用物件和人名都去掉，核心动作、因果或两物的关系仍须不同。"
                    "同一关系换道具、换背景、改说法、换图表形状、把局部放大，仍然算重复。",
                    "可以换一件发生的事、一个不同的见证者做出的动作或一条可见的证据。"
                    "认真、克制的画面也能有戏剧性。警示不要暗示另一种未经核实的处置是安全的。"
                    "核对人物状态和事情先后是否自洽，不能靠文案否定画面里真实发生的事。",
                ])
                parts.extend("- " + old for old in s["previous"])
            rules = rule("idea").replace("{下层岗位表}", self.roster(lower) or "（暂无）")
            return [task("idea", stage, rules, "\n".join(parts), schema)]
        out = []
        for p in s["paths"]:
            act = p[stage]
            if not act:
                continue
            slot = S(post=E(*(a["post"] for a in act)), item=T, basis=T, design=T, why=T)
            schema = S(slots=L(slot, len(act)))
            parts = [self.read_text(s), "", self.idea_text(p)]
            if stage == "表现" and p.get("元素"):
                parts.extend(["", "元素层已经定下的"])
                for a in p["元素"]:
                    parts.append(f"- {a['post']} {self.net.posts[a['post']]['name']}　{a['slot']['design']}")
            parts.extend(["", f"上场的岗位（共 {len(act)} 个，每个写一格）"])
            needs = {x["post"]: x["why"] for x in p["idea"]["needs"]}
            for a in act:
                parts.append(self.post_text(a["post"], a["items"]))
                if a["post"] in needs:
                    parts.append("本条创意特别需要本岗解决　" + needs[a["post"]])
                parts.append("")
            tid = f"{'E' if stage == '元素' else 'P'}-{p['no']}"
            rules = rule("element" if stage == "元素" else "express")
            out.append(task(tid, stage, rules, "\n".join(parts), schema))
        return out

    def open(self, topic, n=3, key=None, *, kind="step"):
        topic = validate(topic, n, key)
        with self.store.transaction():
            self.net.refresh()
            pool = {layer: [p["id"] for p in self.net.on(layer)] for layer in LAYERS}
            s = {"id": secrets.token_hex(16), "kind": kind, "topic": topic, "key": key or topic_key(topic),
                 "n": n, "stage": "审题", "paths": [], "dropped": [], "pool": pool, "started": int(time.time())}
            self.store.save(s)
            return self.output(s)

    def submit(self, sid, answers):
        with self.store.transaction():
            self.net.refresh()
            s = self._get(sid)
            if s["stage"] == "完成":
                return self.output(s)
            tasks = self.tasks(s)
            errors = self._check_schema(tasks, answers)
            if not errors:
                errors = self._apply(s, answers)
            if errors:
                return {"session": sid, "stage": tasks[0]["stage"], "done": False, "errors": errors, "tasks": tasks}
            if s["stage"] == "完成":
                self._exclude_concurrent(s)
                s["trail"] = self.trail(s)
                if s["trail"]:
                    self.net.remember(s["key"], s["topic"], s["trail"], sid=sid)
            self.store.save(s)
            return self.output(s)

    def _exclude_concurrent(self, s):
        """其他会话可能在创意校验后交稿。与写入历史共用一次事务，冲突只弃该路。"""
        past = self.net.past(s["key"])
        if not past:
            return
        prior = {(p["post"], p.get("item", ""), p.get("focus")) for p in past}
        unique = []
        for path in s["paths"]:
            idea = path["idea"]
            pair = (path["post"], idea["item"], path.get("focus"))
            if pair in prior or any(too_close(idea["picture"], p.get("picture", "")) for p in past):
                s["dropped"].append({"post": path["post"], "reason": "同题另一个会话已先交付这条路径或相近画面。"})
            else:
                unique.append(path)
        s["paths"] = unique

    @staticmethod
    def _check_schema(tasks, answers):
        errors = []
        if not isinstance(answers, dict) or set(answers) != {t["id"] for t in tasks}:
            return ["本步需要且只接受这些任务　" + "、".join(t["id"] for t in tasks)]
        for t in tasks:
            for e in jsonschema.Draft202012Validator(t["schema"]).iter_errors(answers[t["id"]]):
                path = "/".join(map(str, e.path))
                errors.append(f"{t['id']} {path}　{e.message[:140]}")
                if len(errors) >= 6:
                    return errors
        return errors

    def _apply(self, s, answers):
        if s["stage"] == "审题":
            return self._read(s, answers["read"])
        if s["stage"] == "创意":
            return self._ideas(s, answers["idea"]["ideas"])
        return self._slots(s, answers)

    def _read(self, s, r):
        ids = s["pool"]["创意"]
        if sorted(f["post"] for f in r["fit"]) != sorted(ids):
            return ["fit 要给全部创意岗位各打一次分　" + "、".join(ids)]
        if not all(r[k].strip() for k in ("subject", "audience", "use", "message", "hard")):
            return ["主角、受众、用途、要点和难处不可留空，未知可写未说明"]
        if not all(f["why"].strip() for f in r["fit"]) or not all(v.strip() for v in r["facts"]):
            return ["请写清对口依据，去掉空白事实"]
        extra = added_claims(s["topic"], r["message"], *r["facts"])
        if extra:
            return ["审题增加了未给出的数字或承诺　" + "、".join(extra)]
        s["read"] = r
        paths = self.net.creative(r, s["n"], s["key"])
        s["paths"] = [{"no": n, **p} for n, p in enumerate(paths, 1)]
        s["previous"] = [p["picture"] for p in self.net.past(s["key"]) if p.get("picture")][-9:]
        s["stage"] = "创意" if paths else "完成"
        if not paths:
            s["dropped"].append({"post": "X" if r["plain"] else "",
                                 "reason": "没有新的对口路径。可增加具体的受众、使用场合或事实。"})
        return []

    def _ideas(self, s, ideas):
        if sorted(i["path"] for i in ideas) != sorted(p["no"] for p in s["paths"]):
            return ["ideas 要和路径一一对应，立不住也要写 ok 为 false"]
        got = {i["path"]: i for i in ideas}
        keep, errors, pictures, pairs = [], [], [], set()
        past = self.net.past(s["key"])
        old_pairs = {(p["post"], p.get("item", ""), p.get("focus")) for p in past}
        for p in s["paths"]:
            i = normalize_item(got[p["no"]])
            name = f"路径 {p['no']}"
            if not i["ok"]:
                if not i["reason"].strip():
                    errors.append(f"{name}　请写明放弃的原因")
                s["dropped"].append({"post": p["post"], "reason": i["reason"]})
                continue
            if not all(i[k].strip() for k in ("picture", "truth", "basis")):
                errors.append(f"{name}　请写清画面、真相和适用判断")
            if i["item"] and i["item"] not in p["items"]:
                errors.append(f"{name}　使用的知识不在这条路径里")
            pair = (p["post"], i["item"], p.get("focus"))
            if pair in pairs or pair in old_pairs:
                errors.append(f"{name}　这条路径已经使用过，请换一条适用知识或放弃")
            if len({v["post"] for v in i["needs"]}) != len(i["needs"]) or any(not v["why"].strip() for v in i["needs"]):
                errors.append(f"{name}　点名岗位不能重复，每个都要说明理由")
            if any(too_close(i["picture"], other) for other in pictures) or any(
                    too_close(i["picture"], old.get("picture", "")) for old in past):
                errors.append(f"{name}　与同题画面过于相似，请更换核心动作或画面关系")
            if extra := added_claims(s["topic"], i["truth"], i["picture"], i["line"]):
                errors.append(f"{name}　题目没给出这些数字或承诺　" + "、".join(extra))
            pictures.append(i["picture"])
            pairs.add(pair)
            p["idea"] = i
            keep.append(p)
        if errors:
            return errors
        s["paths"] = keep
        self._next_layer(s, "元素")
        return []

    def _slots(self, s, answers):
        layer = s["stage"]
        errors = []
        for p in s["paths"]:
            act = p[layer]
            if not act:
                continue
            tid = f"{'E' if layer == '元素' else 'P'}-{p['no']}"
            slots = answers[tid]["slots"]
            if sorted(x["post"] for x in slots) != sorted(a["post"] for a in act):
                errors.append(f"{tid}　每个上场岗位须写一格")
                continue
            got = {x["post"]: x for x in slots}
            for a in act:
                x = normalize_item(got[a["post"]])
                tag = f"{tid} {a['post']}"
                if x["design"].strip().strip("。！. ") in ("", "无", "留空", "待填", "待定", "按常规", "不适用"):
                    errors.append(f"{tag}　design 需给制作决定。即使不用知识也要写明保留什么、怎样处理。"
                                  "若决定省去多余标注，写具体如何用现有物件或图形表达。不能只写留空。")
                if not x["why"].strip() or not x["basis"].strip():
                    errors.append(f"{tag}　请写完整原因 why 和适用判断 basis")
                if x["item"] and x["item"] not in a["items"]:
                    errors.append(f"{tag}　知识编号必须来自该岗位的候选")
                if layer == "元素" and (extra := added_claims(s["topic"], x["design"])):
                    errors.append(f"{tag}　题目没给出这些数字或承诺　" + "、".join(extra))
                a["slot"] = {k: x[k] for k in ("item", "basis", "design", "why")}
        if errors:
            return errors
        if layer == "元素":
            self._next_layer(s, "表现")
        else:
            s["stage"] = "完成"
        return []

    def _next_layer(self, s, layer):
        taken = []
        for p in s["paths"]:
            i = p["idea"]
            needs = {v["post"]: v["why"] for v in i["needs"]}
            up = [p["post"]] + [a["post"] for a in p.get("元素", [])]
            query = " ".join([i["picture"], i["truth"], s["read"]["message"]])
            p[layer] = self.net.lower(layer, up, needs, query, s["key"], p["post"], taken)
            taken.extend(a["post"] for a in p[layer])
        if taken:
            s["stage"] = layer
        elif layer == "元素" and s["paths"]:
            self._next_layer(s, "表现")
        else:
            s["stage"] = "完成"

    def _explain(self, activation, answer):
        item = self.net.items.get(answer["item"])
        return {"上场原因": activation["why"], "用的知识": item["name"] if item else "",
                "知识编号": answer["item"], "适用判断": answer["basis"],
                "道理": item["why"] if item else "", "先问": item.get("check", "") if item else "",
                "分项": activation.get("factors", {}), "得分": activation.get("score"),
                "候选": activation.get("candidates", [])}

    def result(self, s):
        out = []
        for p in s["paths"]:
            i = p["idea"]
            post = PLAIN if p["post"] == "X" else self.net.posts[p["post"]]
            idea = {"编号": f"{s['id']}-{p['no']}",
                    "创意": {"岗位": f"{p['post']} {post['name']}", **self._explain(p, i),
                           "靠的真相": i["truth"], "画面": i["picture"], "主要的一句字": i["line"]},
                    "发布前核对": publication_check(s["read"], i.get("confirm", "")),
                    "其余": "未特别说明的元素和表现按常规处理。"}
            for layer in LAYERS[1:]:
                slots = {}
                for a in p.get(layer, []):
                    x = a["slot"]
                    slots[a["post"]] = {"岗位": self.net.posts[a["post"]]["name"], "决定": x["design"],
                                         "为什么": x["why"], **self._explain(a, x)}
                idea[layer] = slots
            idea["制作说明"] = rendering(s["topic"], idea)
            out.append(idea)
        return out

    def trail(self, s):
        paths = []
        for p in s["paths"]:
            used, checked = [], []
            for a in [p] + [x for layer in LAYERS[1:] for x in p.get(layer, [])]:
                accepted = (a["idea"] if "idea" in a else a["slot"])["item"]
                for item in a["items"]:
                    checked.append(item)
                    if item == accepted:
                        used.append(item)
                        break
            paths.append({"no": p["no"], "post": p["post"], "item": p["idea"]["item"],
                          "focus": p.get("focus"), "picture": p["idea"]["picture"],
                          **{k: [a["post"] for a in p.get(k, [])] for k in LAYERS[1:]},
                          "used_items": used, "checked": checked})
        return paths

    def output(self, s):
        sid = s["id"]
        row = {"session": sid, "topic": s["topic"], "stage": s["stage"], "done": s["stage"] == "完成"}
        if row["done"]:
            return {**row, "read": s.get("read"), "ideas": self.result(s), "dropped": s["dropped"],
                    "trail": s.get("trail", []), "ratings": self.store.ratings(sid)}
        return {**row, "tasks": self.tasks(s)}

    def _get(self, sid):
        return self.store.session(sid)

    def resume(self, sid):
        with self.store.transaction():
            return self.output(self._get(sid))

    def feedback(self, idea, good):
        if not isinstance(idea, str) or not re.fullmatch(r"[0-9a-f]{32}-[123]", idea):
            raise ValueError("请提供有效的思路编号")
        sid, no = idea.rsplit("-", 1)
        with self.store.transaction():
            s = self._get(sid)
            path = next((p for p in s.get("trail", []) if p["no"] == int(no)), None)
            if not path:
                raise KeyError("没有这条已完成的思路")
            changed = self.net.credit(path, good, idea=idea)
            return {"ok": True, "changed": changed, "good": good}


def reconsider(flow, job, answers, do):
    """仅当复问整组放弃时，让尚未独立出过稿的岗位脱离例子试一次。"""
    if job["stage"] != "创意" or flow._check_schema(job["tasks"], answers):
        return answers
    rows = answers["idea"]["ideas"]
    if not rows or any(i["ok"] or not i["reason"].strip() for i in rows):
        return answers
    s = flow._get(job["session"])
    if not s.get("previous") or s["kind"] != "auto":
        return answers
    if sorted(i["path"] for i in rows) != sorted(p["no"] for p in s["paths"]):
        return answers
    used = set()
    paths = []
    for path in s["paths"]:
        if path.get("allow_free") and path["post"] not in used:
            paths.append({**path, "items": []})
            used.add(path["post"])
    if not paths:
        return answers
    task = flow.tasks({**s, "paths": paths})[0]
    task["rules"] += ("\n本次是仅凭岗位专业能力的独立构思。资料库的例子没有通过条件，"
                      "所以不给例子。现在围绕每个岗位自身的观察方法重新找画面，item 必须为空。"
                      "不加商品或现实世界的新事实。可以设计象征、格式、动作和可信的日常情境。"
                      "如果岗位本身仍不适合，可以放弃，并说明原因。")
    draft = do([task])
    if flow._check_schema([task], draft):
        return answers
    extra = draft["idea"]["ideas"]
    if sorted(i["path"] for i in extra) != sorted(p["no"] for p in paths) or any(i["item"] for i in extra):
        return answers
    replacements = {i["path"]: i for i in extra if i["ok"]}
    return {"idea": {"ideas": [replacements.get(i["path"], i) for i in rows]}}


def complete(flow, r, do, *, repairs=1, progress=None):
    """按步骤写作。接口超时、断线、扣款不确定时由调用方决定何时恢复。"""
    for _ in range(4):
        if r.get("done"):
            break
        if progress:
            progress(r)
        tasks = r["tasks"]
        answers = reconsider(flow, r, do(tasks), do)
        for attempt in range(repairs + 1):
            r = flow.submit(r["session"], answers)
            if not r.get("errors"):
                break
            if attempt == repairs:
                raise ValueError("答案校验未通过　" + " / ".join(r["errors"][:5]))
            errors = r["errors"]
            fixes = []
            for t in tasks:
                # 只重写有错的元素或表现任务，跨路径的创意仍由同一位写手统一检查。
                if len(tasks) > 1 and all(re.match("[EP]-[123] ", e) for e in errors) and not any(
                        e.startswith(t["id"] + " ") for e in errors):
                    continue
                note = "\n上份答案未通过程序校验。请根据核对意见，按原格式重新提交完整答案。\n"
                fixes.append({**t, "input": t["input"] + note + "\n".join(errors[:6])
                              + "\n待改的答案\n" + pack(answers.get(t["id"]))[:3600]})
            answers.update(do(fixes))
    if not r.get("done"):
        raise RuntimeError("四步结束后仍未产出")
    return r


def run(flow, topic, do, n=3, key=None, **options):
    return complete(flow, flow.open(topic, n, key, kind="auto"), do, **options)
