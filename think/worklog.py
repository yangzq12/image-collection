"""每个岗位独立提交、停止与恢复。页面只展示岗位交付物和派工依据。"""

import json
import time

import codex_client
import materials
import recording
import storyboard
from flow import Flow, task_signature
from storage import pack
from team import adjusted_fields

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


STAGE_IDS = {
    "资料": "intake",
    "审题": "read",
    "盲读": "blind",
    "核对": "gate",
    "修改": "fix",
    "优选": "rank",
    "统稿": "compose",
}


def perform(task, name, check, photos=()):
    check()
    return codex_client.ask(
        name, task["rules"], task["input"], task["schema"], photos=photos, check=check
    )


class Assignments:
    def __init__(self, flow):
        self.db = flow.store
        self.flow = flow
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
                self._rejected((sid, s["stage"], 1, key))
                self.db.rows(
                    """UPDATE role_calls SET state='failed',answer=NULL WHERE sid=? AND stage=? AND pass=?
                       AND task=?""",
                    (sid, s["stage"], 1, key),
                )

    def answer(self, sid, tasks, check):
        s = self.db.session(sid)
        (task,) = tasks
        photos = materials.for_job(self.db, sid, s["materials"]["products"]) if task["photos"] else []
        batch = (sid, s["stage"], 1)
        self.db.rows(
            """INSERT OR IGNORE INTO role_calls (sid,stage,pass,task,post,path,title,state)
               VALUES(?,?,?,?,?,?,?,'queued')""",
            (*batch, task["id"], task["id"], 1, s["stage"] + " · " + task["choice"]["agent"]["name"]),
        )
        # 同一会话始终只有一个待交付的岗位。发生中断时保留已提交的响应供原任务复用。
        reply = self._execute(batch, task, photos, check, s)
        check()
        return {task["id"]: reply}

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
            methods = task["methods"]
            mapping = {
                "selection": storyboard.choice_summary(task["choice"]),
                "step": len(s["story"]["steps"]) + 1,
            }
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
                self.db, "writing", batch[0], task, task["id"], row["title"], request, cycle=batch[2]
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
            "story": storyboard.view(s),
        }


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
