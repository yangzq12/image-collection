"""每个岗位独立提交、停止与恢复。页面只展示岗位交付物和派工依据。"""

import json
import time
from concurrent.futures import wait

import codex_client
import materials
from flow import Flow, task_signature
from storage import pack
from team import TITLES, collect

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
            self.db.conn.executescript(TABLE)

    def invalidate(self, sid, tasks):
        """只重问仍不合格的岗位。其他岗位已修正的交付仍可复用。"""
        with self.db.transaction():
            s = self.db.session(sid)
            for key in tasks:
                self.db.rows(
                    """UPDATE role_calls SET state='failed',answer=NULL WHERE sid=? AND stage=? AND pass=?
                       AND task=?""",
                    (sid, s["stage"], 2 if s.get("revised") else 1, key),
                )

    def answer(self, sid, tasks, check):
        s = self.db.session(sid)
        stage = s["stage"]
        if stage == "审题" and "intake" in s and "sources" not in s and self.catalog:
            refs = collect(self.catalog, s["intake"], s["materials"]["images"])
            with self.db.transaction():
                s.update(refs)
                self.db.save(s)
        photos = (
            materials.for_job(self.db, sid, s.get("materials", {}).get("products", []))
            if stage == "资料"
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
        pending = {t["id"]: self.workers.submit(self._execute, batch, t, photos, check) for t in tasks}
        # 所有同层会话都退出后才允许重试，避免同一任务被两个调用同时写入。
        wait(pending.values())
        check()
        return {key: future.result() for key, future in pending.items()}

    def _execute(self, batch, task, photos, check):
        check()
        key = (*batch, task["id"])
        repair = task.get("repair_of")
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
            reply = perform(task, row["title"], check, photos)
            good = not Flow._check_schema([task], {task["id"]: reply})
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
    """只保留便于按方向打开和对照的内容。评分明细、原始请求和模型事件留在后台。"""
    data = {
        k: p[k] for k in ("no", "post", "why", "items", "idea", "passed", "reader", "edit") if k in p
    }
    for layer in ("元素", "表现"):
        data[layer] = [
            {k: v[k] for k in ("post", "why", "items", "slot") if k in v} for v in p.get(layer, [])
        ]
    return data
