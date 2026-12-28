"""每个岗位独立提交、停止与恢复。页面只展示岗位交付物和派工依据。"""

import json
import time
from concurrent.futures import wait

import codex_client
import materials
import recording
from flow import Flow, panel, task_signature
from storage import pack
from team import TITLES, adjusted_fields, collect

TABLE = """
CREATE TABLE IF NOT EXISTS role_calls (
 sid TEXT NOT NULL REFERENCES sessions(sid), stage TEXT NOT NULL,
 pass INTEGER NOT NULL, task TEXT NOT NULL, post TEXT NOT NULL, path INTEGER NOT NULL,
 title TEXT NOT NULL, state TEXT NOT NULL, started INTEGER, finished INTEGER,
 attempts INTEGER NOT NULL DEFAULT 0, signature TEXT NOT NULL DEFAULT '', answer TEXT,
 PRIMARY KEY(sid,stage,pass,task)
);
"""


def millis():
    return time.time_ns() // 1000000


def label(task, posts):
    post = task.get("post")
    return posts[post]["name"] if post else TITLES.get(task["stage"], task["stage"])


STAGE_IDS = {
    "资料": "intake",
    "审题": "read",
    "盲读": "blind",
    "核对": "gate",
    "修改": "fix",
    "优选": "rank",
    "统稿": "compose",
}


def role_id(task):
    return task.get("post") or STAGE_IDS.get(task["stage"], task["id"])


def task_context(s, task, net):
    """保留实际分配给当前岗位的方法编号和方向映射。旁注不参与模型输入。"""
    stage = task["stage"]
    path = next((p for p in s["paths"] if p["no"] == task.get("path")), None)
    keys = []
    mapping = {}
    if stage == "优选":
        mapping["letters"] = {key: p["no"] for key, p in panel(s).items()}
    elif stage == "核对":
        mapping["directions"] = [p["no"] for p in s["paths"] if not p.get("passed")]
        keys = [
            p["idea"]["item"]
            for p in s["paths"]
            if not p.get("passed") and p["idea"].get("item") and not s["read"]["plain"]
        ]
    elif path:
        if task.get("post", "").startswith(("E", "P")):
            layer = "表现" if stage == "表现" else "元素"
            slot = next((a for a in path.get(layer, []) if a["post"] == task["post"]), {})
            keys = slot.get("items", [])
        elif stage in ("创意", "修改"):
            keys = path["items"]
    return [
        {"id": k, "name": net.items[k]["name"]} for k in dict.fromkeys(keys) if k in net.items
    ], mapping


def perform(task, name, check, photos=()):
    check()
    return codex_client.ask(
        name, task["rules"], task["input"], task["schema"], photos=photos, check=check
    )


class Assignments:
    def __init__(self, flow, workers):
        self.db = flow.store
        self.flow = flow
        self.workers = workers
        self.catalog = None
        with self.db.mutex:
            self.db.conn.executescript(TABLE + recording.SCHEMA)

    def _rejected(self, key):
        self.db.rows(
            """UPDATE dispatches SET state='rejected' WHERE state='done' AND seq=(
                SELECT MAX(seq) FROM dispatches WHERE scope='writing' AND owner=? AND stage=? AND pass=? AND task=?
            )""",
            key,
        )

    def invalidate(self, sid, tasks):
        """只重问仍不合格的岗位。其他岗位已修正的交付仍可复用。"""
        with self.db.transaction():
            s = self.db.session(sid)
            for key in tasks:
                self._rejected((sid, s["stage"], 2 if s.get("revised") else 1, key))
                self.db.rows(
                    """UPDATE role_calls SET state='failed',answer=NULL WHERE sid=? AND stage=? AND pass=?
                       AND task=?""",
                    (sid, s["stage"], 2 if s.get("revised") else 1, key),
                )

    def answer(self, sid, tasks, check):
        s = self.db.session(sid)
        stage = s["stage"]
        if stage == "审题" and "intake" in s and "sources" not in s and self.catalog:
            query = {"intake": s["intake"], "images": s["materials"]["images"]}
            task = {"id": "sources", "stage": "检索"}
            request = {
                "kind": "program",
                "version": 1,
                "request": query,
                "images": [],
                "methods": [],
                "mapping": {},
                "policy": {"tools": ["references", "find_methods"], "skills": []},
            }
            with recording.Dispatch(
                self.db, "writing", sid, task, "sources", "检索案例", request
            ) as dispatch:
                refs = collect(self.catalog, query["intake"], query["images"])
                with self.db.transaction():
                    s.update(refs)
                    self.db.save(s)
                    dispatch.finish(refs)
        photos = (
            materials.for_job(self.db, sid, s.get("materials", {}).get("products", []))
            if stage in ("资料", "统稿")
            else []
        )
        batch = (sid, stage, 2 if s.get("revised") else 1)
        with self.db.transaction():
            for task in tasks:
                self.db.rows(
                    """INSERT OR IGNORE INTO role_calls (sid,stage,pass,task,post,path,title,state)
                       VALUES(?,?,?,?,?,?,?,'queued')""",
                    (
                        *batch,
                        task["id"],
                        task.get("post", ""),
                        task.get("path", 0),
                        label(task, self.flow.net.posts),
                    ),
                )
        pending = {
            t["id"]: self.workers.submit(self._execute, batch, t, photos, check, s) for t in tasks
        }
        # 所有同层会话都退出后才允许重试，避免同一任务被两个调用同时写入。
        wait(pending.values())
        check()
        return {key: future.result() for key, future in pending.items()}

    def _execute(self, batch, task, photos, check, s):
        check()
        key = (*batch, task["id"])
        repair = task.get("repair_of")
        if repair:
            self._rejected(key)
        signature = repair or task_signature(task)
        where = " WHERE sid=? AND stage=? AND pass=? AND task=?"
        row = self.db.first("SELECT * FROM role_calls" + where, key)
        # 修正时必须重问。续写时，同轮同输入的修正版可直接重新参加整体验收。
        if not repair and row["state"] == "done" and row["signature"] == signature and row["answer"]:
            return json.loads(row["answer"])
        self.db.rows(
            """UPDATE role_calls SET state='running',attempts=attempts+1,signature=?,
               answer=NULL,started=?,finished=NULL"""
            + where,
            (signature, millis(), *key),
        )
        try:
            refs = recording.products(s.get("materials", {}).get("products", [])) if photos else []
            methods, mapping = task_context(s, task, self.flow.net)
            request = recording.packet(
                row["title"],
                task["rules"],
                task["input"],
                task["schema"],
                refs,
                photos,
                methods=methods,
                mapping=mapping,
            )
            with recording.Dispatch(
                self.db, "writing", batch[0], task, role_id(task), row["title"], request, cycle=batch[2]
            ) as dispatch:
                reply = perform(task, row["title"], check, photos)
                good = not Flow._check_schema([task], {task["id"]: reply})
                with self.db.transaction():
                    adjusted = adjusted_fields(s, task["id"], reply) if good else {}
                    dispatch.finish(reply, "done" if good else "invalid", adjusted=adjusted)
                    self.db.rows(
                        "UPDATE role_calls SET state=?,finished=?,answer=?" + where,
                        ("done" if good else "failed", millis(), pack(reply) if good else None, *key),
                    )
                return reply
        except Exception:
            self.db.rows(
                "UPDATE role_calls SET state='interrupted',finished=?" + where, (millis(), *key)
            )
            raise

    def trace(self, s, state):
        calls = []
        for row in self.db.rows(
            """SELECT stage,task,pass,post,path,title,state,started,finished,attempts
               FROM role_calls WHERE sid=? ORDER BY rowid""",
            (s["id"],),
        ):
            entry = dict(row)
            if entry["state"] in ("queued", "running") and state not in (
                "running",
                "queued",
                "stopping",
            ):
                entry["state"] = "interrupted"
            calls.append(entry)
        return {
            "calls": calls,
            "intake": s.get("intake"),
            "sources": s.get("sources", []),
            "suggested": s.get("suggested", []),
            "assigned": s.get("assigned", []),
            "paths": [direction(p) for p in s["paths"]],
            "dropped": s.get("dropped", []),
            "readings": s.get("history", []),
            "order": s.get("order", []),
            "revised": s.get("revised", False),
        }


def direction(p):
    """过程图只带方向摘要，完整的岗位交付按所属任务单独读取。"""
    data = {
        k: p[k] for k in ("no", "post", "why", "items", "idea", "passed", "reader", "edit") if k in p
    }
    for layer in ("元素", "表现"):
        data[layer] = [
            {k: v[k] for k in ("post", "why", "items", "slot") if k in v} for v in p.get(layer, [])
        ]
    return data


def writing_records(db, sid, *, active):
    """旧任务只能展现真实保存的答复，绝不以现在的模板伪造历史输入。"""
    entries = recording.records(db, "writing", sid, active=active)
    found = {(e["stage"], e["pass"], e["task"]) for e in entries}
    older = []
    for row in db.rows(
        """SELECT task,stage,pass,post,path,title,state,started,finished,attempts,answer
           FROM role_calls WHERE sid=? ORDER BY rowid""",
        (sid,),
    ):
        item = dict(row)
        if (item["stage"], item["pass"], item["task"]) in found or not item["attempts"]:
            continue
        older.append(
            {
                **{k: v for k, v in item.items() if k not in ("post", "answer", "attempts")},
                "kind": "legacy",
                "request": None,
                "response": json.loads(item["answer"] or "null"),
                "attempt": item["attempts"],
                "role": item["post"] or STAGE_IDS.get(item["stage"], item["task"]),
                "methods": [],
                "tools": [],
                "images": [],
                "mapping": {},
                "policy": {},
                "repair": False,
            }
        )
    return older + entries
