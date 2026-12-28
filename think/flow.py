"""单一方向的会话。原子地接收一个岗位的交付，记入画面稿，再派下一岗。"""

import hashlib
import re
import secrets
import time

import finishing
import jsonschema
import recording
import storyboard
import team
from net import Net, topic_key
from positions import NAMES, ORDER, select
from revision import RATIOS
from storage import pack


def validate(topic, n=1, key=None):
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("请写一句想做什么图、想让谁明白什么")
    if re.search(r"[\x00\ud800-\udfff]", topic):
        raise ValueError("请删除需求中的无效字符")
    if not 1 <= len(topic.strip()) <= 800:
        raise ValueError("题目请控制在 800 个字以内")
    if type(n) is not int or n != 1:
        raise ValueError("每次只完善一份提示词")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[\w.-]{1,64}", key)):
        raise ValueError("历史分组须为 1 至 64 个字母、数字、汉字或 ._-")
    return topic.strip()


class Flow:
    def __init__(self, net=None, keep=True):
        self.net = net or (Net() if keep else Net.isolated())
        if not keep and self.net.store.file:
            raise ValueError("临时流程请使用 Net.isolated()")
        self.store = self.net.store

        self.catalog = None

    def open(self, topic, n=1, key=None, *, kind="step", focus=(), ratio="", materials=None):
        topic = validate(topic, n, key)
        if ratio not in RATIOS:
            raise ValueError("请选择有效的画幅")
        with self.store.transaction():
            self.net.refresh()
            if (
                not isinstance(focus, (list, tuple))
                or len(focus) > 3
                or any(
                    not isinstance(k, str) or k not in self.net.items or self.net.status(k) != "在用"
                    for k in focus
                )
            ):
                raise ValueError("最多选用三种在用方法")
            group = key or topic_key(topic)
            history = self.net.past(group)
            s = {
                "id": secrets.token_hex(16),
                "kind": kind,
                "topic": topic,
                "ratio": ratio,
                "key": group,
                "n": 1,
                "stage": NAMES["intake"],
                "started": int(time.time()),
                "focus": list(focus),
                "materials": materials or {"intro": "", "products": [], "images": []},
                "previous": history[-1].get("agents", {}) if history else {},
            }
            storyboard.begin(s)
            self._advance(s)
            self.store.save(s)
            return self.output(s)

    def _sources(self, s, choice):
        query = {"intake": s["intake"], "images": s["materials"]["images"]}
        if self.catalog is None:
            s.update(sources=[], suggested=[])
            storyboard.record(s, "sources", choice, "未连接图库", "本次只使用题目与方法库。", skip=True)
            return
        work = {"id": "sources", "stage": NAMES["sources"]}
        request = {
            "kind": "program",
            "version": 1,
            "request": query,
            "images": [],
            "methods": [],
            "mapping": {"selection": storyboard.choice_summary(choice)},
            "policy": {"tools": ["references", "find_methods"], "skills": []},
        }
        with recording.Dispatch(
            self.store, "writing", s["id"], work, "sources", NAMES["sources"], request
        ) as dispatch:
            refs = team.collect(self.catalog, query["intake"], query["images"])
            s.update(refs)
            dispatch.finish(refs)
        storyboard.record(
            s,
            "sources",
            choice,
            f"找到 {len(s['sources'])} 个案例，关联 {len(s['suggested'])} 种方法。",
            "案例只帮助选择方法，不自动作为生图附件。",
        )

    def _advance(self, s):
        """跳过明确没有对象的岗位，但每个岗位在结构图中占有独立的一步。"""
        s.pop("pending", None)
        for role in ORDER[len(s["story"]["steps"]) :]:
            choice = select(self.net, role, s)
            if role == "sources":
                self._sources(s, choice)
            elif choice["agent"] is None:
                storyboard.record(s, role, choice, "不启用", choice["why"], skip=True)
            else:
                s["stage"] = NAMES[role]
                s["pending"] = team.assign(self.net, s, role, choice)
                return
        s["stage"] = "完成"
        s["delivery"] = [finishing.delivery(s)]
        s["trail"] = [finishing.trail(s)]
        self.net.remember(s["key"], s["topic"], s["trail"], sid=s["id"])

    def submit(self, sid, answers):
        with self.store.transaction():
            self.net.refresh()
            s = self._get(sid)
            if s["stage"] == "完成":
                return self.output(s)
            tasks = self.tasks(s)
            errors = self._check_schema(tasks, answers)
            work = tasks[0]
            if not errors:
                errors = team.apply(s, work, answers[work["id"]])
            if errors:
                return {**self.output(s), "errors": errors}
            self._advance(s)
            self.store.save(s)
            return self.output(s)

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

    def output(self, s):
        row = {
            "session": s["id"],
            "topic": s["topic"],
            "stage": s["stage"],
            "done": s["stage"] == "完成",
            "story": storyboard.view(s),
        }
        if row["done"]:
            return {
                **row,
                "read": s.get("read"),
                "focus": s.get("focus", []),
                "ratio": s.get("ratio", ""),
                "ideas": s["delivery"],
                "trail": s.get("trail", []),
                "ratings": self.store.ratings(s["id"]),
            }
        return {**row, "tasks": self.tasks(s)}

    @staticmethod
    def tasks(s):
        if "pending" not in s:
            raise ValueError("这是旧流程中未完成的稿件，请保留原始资料并重新整理提示词。")
        return [s["pending"]]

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


def task_signature(task):
    return hashlib.sha256(pack(task).encode()).hexdigest()


class Rejected(ValueError):
    """重交仍有不合格的部分。留下任务编号，用于下一次续写。"""

    def __init__(self, tasks, errors):
        super().__init__("答案校验未通过　" + " / ".join(errors[:4]))
        self.tasks = [task["id"] for task in tasks]


def corrections(tasks, answers, errors):
    """只纠正同一份交付的格式、事实或硬性约束，不另起方向。"""
    work = tasks[0]
    previous = pack(answers.get(work["id"]))[:10000] if isinstance(answers, dict) else ""
    note = "\n请只修正以下问题，沿用原画面和格式。\n" + "\n".join(errors[:4]) + "\n原交付　" + previous
    return [{**work, "input": work["input"] + note, "repair_of": task_signature(work)}]


def complete(flow, value, do):
    for _ in ORDER:
        if value["done"]:
            return value
        tasks = value["tasks"]
        answers = do(tasks)
        value = flow.submit(value["session"], answers)
        if errors := value.get("errors"):
            value = flow.submit(value["session"], do(corrections(tasks, answers, errors)))
            if errors := value.get("errors"):
                raise Rejected(tasks, errors)
    if not value["done"]:
        raise ValueError("创作步骤未能收束")
    return value


def form_templates(s, tasks):
    def blank(schema):
        if schema["type"] == "object":
            return {k: blank(v) for k, v in schema["properties"].items()}
        if schema["type"] == "array":
            return [blank(schema["items"]) for _ in range(schema.get("minItems", 0))]
        if schema["type"] == "boolean":
            return False
        return schema["enum"][0] if len(schema.get("enum", [])) == 1 else ""

    return {work["id"]: blank(work["schema"]) for work in tasks}
