"""共用画面稿。逐字段保存变更，不让后续岗位重新生成或覆盖已落实的细项。"""

from positions import ELEMENTS, EXPRESSION, NAMES, ORDER, QUESTIONS, summary

FIELDS = {
    "topic": "原始需求",
    "subject": "要表现的对象",
    "facts": "已知资料",
    "visible": "照片可见",
    "unknown": "尚未确认",
    "message": "核心信息",
    "use": "用途",
    "audience": "给谁看",
    "hard": "必须遵守",
    "copy": "用字要求",
    "truth": "构思依据",
    "picture": "整体画面",
    **{code: NAMES[code] for code in (*ELEMENTS, *EXPRESSION)},
    "ratio": "画幅",
    "avoid": "特别避免",
    "references": "附图用途",
}
GROUPS = [
    {
        "title": "需求与依据",
        "fields": [
            "topic",
            "subject",
            "facts",
            "visible",
            "unknown",
            "use",
            "audience",
            "message",
            "hard",
            "copy",
        ],
    },
    {"title": "核心画面", "fields": ["truth", "picture"]},
    {"title": "画面元素", "fields": list(ELEMENTS)},
    {"title": "表现方式", "fields": list(EXPRESSION)},
    {"title": "制图要求", "fields": ["ratio", "avoid", "references"]},
]
COPY = {"none": "不另加文字", "literal": "逐字保留指定原文", "write": "可根据需求拟写文案"}


def plan(role):
    return {"role": role, "title": NAMES[role], "question": QUESTIONS[role]}


def choice_summary(choice):
    return {
        "agent": summary(choice["agent"]) if choice.get("agent") else None,
        "why": choice["why"],
        "by": choice["by"],
        "options": choice["options"],
    }


def begin(s):
    s["frame"] = {"topic": s["topic"]}
    if s.get("ratio"):
        s["frame"]["ratio"] = s["ratio"]
    s["story"] = {
        "version": 1,
        "groups": GROUPS,
        "fields": FIELDS,
        "plan": [plan(role) for role in ORDER],
        "initial": s["frame"].copy(),
        "steps": [],
    }
    s["choices"] = {}


def record(s, role, choice, decision, why="", *, skip=False, methods=(), **fields):
    steps = s["story"]["steps"]
    if role != ORDER[len(steps)]:
        raise RuntimeError("请按画面稿的岗位顺序交付")
    changes = []
    for key, value in fields.items():
        if key not in FIELDS:
            raise KeyError(key)
        if isinstance(value, list):
            value = "\n".join(t.strip() for t in value if t.strip())
        value = value.strip()
        before = s["frame"].get(key, "")
        if before == value:
            continue
        if before and key != "picture":
            raise ValueError("不能覆盖已经交付的字段　" + FIELDS[key])
        s["frame"][key] = value
        changes.append({"field": key, "before": before, "after": value})
    steps.append(
        {
            "role": role,
            "status": "skip" if skip else "done",
            "selection": choice_summary(choice),
            "decision": decision,
            "why": why,
            "changes": changes,
            "methods": list(methods),
        }
    )


def view(s):
    """交付、轮询和归档用同一结构。历史步骤可从 initial 依次应用精确差分还原。"""
    if "story" not in s:
        return None
    pending = s.get("pending")
    return {
        **s["story"],
        "frame": s["frame"],
        "assigned": {k: choice_summary(v) for k, v in s["choices"].items()},
        "current": {"role": pending["id"], "selection": choice_summary(pending["choice"])}
        if pending
        else None,
    }
