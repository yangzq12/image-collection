"""四步写作的执行与恢复。一个主题同一时间只有一个自动任务。"""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import re
import secrets
import time

import llm
import lookup_rank
import review
import series
from flow import complete, Flow, validate, STAGES, KINDS
from net import Net, DATA, topic_key
from storage import Store
from preflight import with_checks

LOG = logging.getLogger("image-collection")
TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    token TEXT PRIMARY KEY, sid TEXT NOT NULL UNIQUE REFERENCES sessions(sid),
    topic_key TEXT NOT NULL, state TEXT NOT NULL, owner TEXT NOT NULL,
    created INTEGER NOT NULL, updated INTEGER NOT NULL, error TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS active_topic ON jobs(topic_key)
    WHERE state IN ('queued','running','stopping');
CREATE TABLE IF NOT EXISTS guided (
    token TEXT PRIMARY KEY, sid TEXT NOT NULL UNIQUE REFERENCES sessions(sid)
);
"""
ACTIVE = ("queued", "running", "stopping")
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")


class Busy(RuntimeError):
    pass


class Cancelled(RuntimeError):
    pass


def writing_fields(s):
    """由已派定的路径提供表单选项，保持与四步协议的任务编号、候选范围一致。"""
    stage = s["stage"]
    if stage == "完成":
        return {}
    if stage == "审题":
        return {"posts": s["pool"]["创意"], "kinds": list(KINDS)}
    if stage == "创意":
        return {"needs": s["pool"]["元素"] + s["pool"]["表现"], "previous": s.get("previous", []),
                "paths": [{"no": p["no"], "post": p["post"], "items": p["items"],
                           "free": p.get("allow_free", True), "focus": p.get("focus")} for p in s["paths"]]}
    return {"paths": [{"id": ("E" if stage == "元素" else "P") + "-" + str(p["no"]), "no": p["no"],
                       "picture": p["idea"]["picture"], "line": p["idea"]["line"],
                       "elements": [a["slot"]["design"] for a in p["元素"]] if stage == "表现" else [],
                       "slots": [{"post": a["post"], "items": a["items"],
                                  "need": next((n["why"] for n in p["idea"]["needs"]
                                                if n["post"] == a["post"]), "")} for a in p[stage]]}
                      for p in s["paths"] if p[stage]]}


def process(pid):
    """同机多个 MCP 进程可同时使用。用启动时间区别被重新分配的进程号。"""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
        return "" if fields[0] == "Z" else f"{pid}/{fields[19]}"
    except (OSError, IndexError):
        try:
            os.kill(int(pid), 0)
            return str(pid)
        except (OSError, ValueError):
            return ""


def ready():
    try:
        llm.config()
        return True
    except (llm.ProviderError, OSError):
        return False


class Runtime:
    stages = STAGES
    runner = staticmethod(complete)

    def __init__(self, flow=None, writer=None):
        self.flow = flow or Flow(Net(store=Store(os.environ.get("THINK_DATABASE") or DATA / "state.sqlite3")))
        self.store = self.flow.store
        self.writer = writer
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="think")
        self.owner = process(os.getpid())
        with self.store.mutex:
            self.store.conn.executescript(TABLE)
        self.recover()

    def close(self):
        self.workers.shutdown(wait=True)
        self.store.close()

    def recover(self):
        """重启后提供续写选择。不能在无明确请求的情况下自动重发付费调用。"""
        with self.store.transaction():
            for job in self.active():
                if job["owner"] != process(job["owner"].split("/")[0]):
                    if self.store.session(job["sid"])["stage"] == "完成":
                        self._set(job["token"], "done")
                    else:
                        self._set(job["token"], "failed", "此前服务中断。已完成的步骤保留，可继续写作。")

    def active(self):
        return self.store.rows("SELECT * FROM jobs WHERE state IN ('queued','running','stopping')")

    def _check(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError("任务标识不正确")
        return self.store.first("SELECT * FROM jobs WHERE token=?", (token,))

    def _job(self, token):
        job = self._check(token)
        if not job:
            raise KeyError("没有这个写作任务")
        return job

    def _set(self, token, state, error=""):
        self.store.rows("UPDATE jobs SET state=?, error=?, updated=? WHERE token=?",
                        (state, error, int(time.time()), token))

    def _capacity(self, key):
        if self.writer is None:
            llm.config()
        jobs = self.active()
        if any(row["topic_key"] == key for row in jobs):
            raise Busy("这道题正在写作，请从最近记录打开")
        if len(jobs) >= 6:
            raise Busy("写作任务较多，请稍后再试")

    def start(self, topic, n=3, token=None, *, wait=False, options=None):
        topic = validate(topic, n)
        token = secrets.token_hex(16) if token is None else token
        with self.store.transaction():
            existing = self._check(token)
            if existing:
                s = self.store.session(existing["sid"])
                if s["topic"] != topic or s["n"] != n or any(s.get(k) != v for k,v in (options or {}).items()):
                    raise Busy("本次标识已用于另一份需求")
                return self.status(token)
            key = topic_key(topic)
            self._capacity(key)
            r = self.flow.open(topic, n, kind="auto", **(options or {}))
            now = int(time.time())
            self.store.rows("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)",
                            (token, r["session"], key, "queued", self.owner, now, now, ""))
        return self.dispatch(token, wait)

    def retry(self, token, *, wait=False):
        with self.store.transaction():
            job = self._job(token)
            if job["state"] not in ("failed", "stopped"):
                return self.status(token)
            self._capacity(job["topic_key"])
            self.store.rows("UPDATE jobs SET owner=? WHERE token=?", (self.owner, token))
            self._set(token, "queued")
        return self.dispatch(token, wait)

    def stop(self, token):
        with self.store.transaction():
            job = self._job(token)
            if job["state"] == "queued":
                self._set(token, "stopped")
            elif job["state"] == "running":
                self._set(token, "stopping")
            return self.status(token)

    def step(self, sid, answers=None):
        """手工继续同一会话。不在自动写手仍工作时改动它的输入。"""
        with self.store.transaction():
            self.store.session(sid)  # 先校验 id，避免把无效的输入交给数据库。
            job = self.store.first("SELECT token,state FROM jobs WHERE sid=?", (sid,))
            if job and job["state"] in ACTIVE:
                raise Busy("仍在自动写作，请等它完成或先在工作台停止，再接手当前步骤。")
            result = self.flow.resume(sid) if answers is None else self.flow.submit(sid, answers)
            if job and result["done"] and job["state"] != "done":
                self._set(job["token"], "done")
            if result["done"]:
                return self.finished(self.store.session(sid), result)
            return result

    def finished(self, s, result):
        return {**with_checks(result, s.get("previous", ())), "series": series.snapshot(self.store, s["id"])}

    def series(self, sid, offset=None):
        return series.timeline(self, sid, offset)

    def guide(self, topic, n, token, *, options=None):
        """同一次点击或断线重发始终对应同一份分步稿，不启动自动写手。"""
        topic = validate(topic, n)
        if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
            raise ValueError("请提供有效的分步写作标识")
        with self.store.transaction():
            old = self.store.first("SELECT sid FROM guided WHERE token=?", (token,))
            if old:
                s = self.store.session(old["sid"])
                if s["topic"] != topic or s["n"] != n or any(s.get(k) != v for k,v in (options or {}).items()):
                    raise Busy("这次提交已用于另一份需求，请刷新后再试")
                return self.sheet(s["id"])
            r = self.flow.open(topic, n, **(options or {}))
            self.store.rows("INSERT INTO guided VALUES(?,?)", (token, r["session"]))
            return self.sheet(r["session"])

    def sheet(self, sid, *, stage=None, answers=None):
        """网页提交时校验页面看到的步骤，避免多人编辑时把旧答案误交到新步骤。"""
        if not isinstance(sid, str) or not re.fullmatch("[a-f0-9]{32}", sid):
            raise ValueError("请输入有效会话编号")
        if stage is not None or answers is not None:
            if stage not in STAGES[:-1] or not isinstance(answers, dict):
                raise ValueError("请提供本步名称和一个答案对象")
            try:
                size = len(json.dumps(answers, ensure_ascii=False, allow_nan=False).encode())
            except (ValueError, RecursionError):
                raise ValueError("答案中包含无法保存的字符或数值") from None
            if size > 96 * 1024:
                raise ValueError("本步答案过长，请精简到 96 KiB 内")
        with self.store.transaction():
            s = self.store.session(sid)
            if stage is not None and stage != s["stage"]:
                raise Busy("本步已提交，打开已保存的进度后继续。")
            reply = self.step(sid, answers)
            saved = self.store.session(sid)
            return {**reply, "topic": saved["topic"], "n": saved["n"], "fields": writing_fields(saved),
                    "read": saved.get("read"), "kind": saved["kind"]}

    def dispatch(self, token, wait):
        task = self.workers.submit(self._execute, token)
        if wait:
            task.result()
        return self.status(token)

    def auto_answer(self, tasks, check):
        check()
        return (self.writer or llm.do)(tasks)

    def _execute(self, token):
        try:
            with self.store.transaction():
                job = self._job(token)
                if job["state"] != "queued":
                    return
                self._set(token, "running")
            r = self.flow.resume(job["sid"])

            def check():
                row = self._job(token)
                if row["state"] == "stopping":
                    raise Cancelled()

            self.runner(self.flow, r, lambda tasks: self.auto_answer(tasks, check))
            self._set(token, "done")
        except Cancelled:
            self._set(token, "stopped")
        except (llm.ProviderError, ValueError) as exc:
            self._set(token, "failed", str(exc)[:350])
        except Exception as exc:
            LOG.error("终止写作任务 %s", type(exc).__name__)
            self._set(token, "failed", "本步未能完成。已经写好的部分会保留，可稍后继续。")

    def status(self, token):
        with self.store.transaction():
            job = self._job(token)
            s = self.store.session(job["sid"])
            result = {"token": token, "session": s["id"], "state": job["state"], "stage": s["stage"],
                      "topic": s["topic"], "n": s["n"], "created": job["created"], "updated": job["updated"],
                      "error": job["error"], "completed": self.stages.index(s["stage"]),
                      "read": s.get("read"), "posts": [p["post"] for p in s["paths"]]}
            if job["state"] == "done":
                result["result"] = self.finished(s, self.flow.output(s))
            return result

    def recent(self, limit=30, offset=0):
        if not (1 <= limit <= 60 and 0 <= offset <= 100_000):
            raise ValueError("记录页码超出范围")
        rows = self.store.rows("""SELECT s.sid,s.updated,s.phase,s.kind,
            json_extract(s.body,'$.topic') AS topic, json_array_length(s.body,'$.paths') AS count,
            j.token,coalesce(j.state, CASE WHEN s.phase='完成' THEN 'done' ELSE 'manual' END) AS state,
            (SELECT count(*) FROM history h JOIN sessions t ON t.sid=h.sid AND t.topic_key=h.topic_key
             WHERE h.topic_key=s.topic_key AND t.phase='完成') AS rounds,
            (SELECT count(*) FROM votes WHERE good=1 AND idea BETWEEN s.sid||'-1' AND s.sid||'-9') AS liked
            FROM sessions s LEFT JOIN jobs j ON s.sid=j.sid
            WHERE s.phase='完成' OR j.token IS NOT NULL OR s.kind='step'
            ORDER BY s.updated DESC, s.rowid DESC LIMIT ? OFFSET ?""", (limit + 1, offset))
        return {"rows": [dict(row) for row in rows[:limit]], "more": len(rows) > limit}

    def find_methods(self, topic, n=5, layer="", prioritize=False):
        lookup_rank.resources()  # 读取文件与建索引放在会话锁外。
        with self.store.mutex:
            net = self.flow.net
            net.refresh()
            return lookup_rank.lookup(net, topic, n, layer, prioritize)

    def network(self):
        net = self.flow.net
        with self.store.transaction():
            net.refresh()
            posts = [{**p, "count": len(net.of(p["id"]))} for p in net.posts.values()]
            current = review.inventory(net)
            items = [{**item, "status": current[key]["status"], "manual": current[key]["manual"],
                      "automatic": current[key]["automatic"], "terms": net.conditions.index.get(key, [])}
                     for key, item in net.items.items()]
            return {"posts": posts, "items": items, "links": review.links(net), "stats": net.stats,
                    "history": self.store.history_size(), "review": review.changes(self.store)}

    def health(self):
        n = self.flow.net
        info = {"ok": True, "model": llm.TEXT, "ready": ready(), "active": len(self.active()), "guided": True,
                "posts": len(n.posts), "items": len(n.items), "links": len(n.links)}
        try:
            info["budget"] = llm.budget()
            s = info["budget"]
            info["ready"] &= s["reserved"] + s["spent"] < s["limit"]
        except llm.OverBudget:
            info.update(ready=False, budget=None)
        return info
