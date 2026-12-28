"""方案创作的执行与恢复。一个主题同一时间只有一个自动任务。"""

import hashlib
import logging
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import codex_client
import lookup_rank
from flow import STAGES, Rejected, complete, form_templates, validate
from illustrations import Illustrations
from net import Net, family, preference, topic_key
from preflight import with_checks
from storage import Busy, Store, pack
from team import TeamFlow
from worklog import Assignments, perform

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


class Cancelled(RuntimeError):
    pass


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


def provide(tasks, check=lambda: None):
    """给已经保存的旧会话保留分步执行入口。每份盲读只提供一张稿。"""
    return {t["id"]: perform(t, t["stage"], check) for t in tasks}


class Runtime:
    stages = STAGES
    runner = staticmethod(complete)

    def __init__(self, file=None, writer=None):
        self.flow = TeamFlow(Net(store=Store(file)))
        self.store = self.flow.store
        self.writer = writer
        self.on_done = None
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="think")
        self.owner = process(os.getpid())
        self.roles = ThreadPoolExecutor(max_workers=3, thread_name_prefix="codex-role")
        self.assignments = Assignments(self.flow, self.roles)
        with self.store.mutex:
            self.store.conn.executescript(TABLE)
        self.illustrations = Illustrations(self.store, self.owner, process)
        self.recover()

    def close(self):
        self.workers.shutdown(wait=True)
        self.roles.shutdown(wait=True)
        self.illustrations.close()
        self.store.close()

    def recover(self):
        """重启后提供续写选择。未经确认不得重发模型请求。"""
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
        self.store.rows(
            "UPDATE jobs SET state=?, error=?, updated=? WHERE token=?",
            (state, error, int(time.time()), token),
        )

    def _capacity(self, key):
        if self.writer is None:
            codex_client.config()
        jobs = self.active()
        if any(row["topic_key"] == key for row in jobs):
            raise Busy("这道题正在写作，请从最近记录打开")
        if len(jobs) >= 6:
            raise Busy("写作任务较多，请稍后再试")

    @staticmethod
    def options(profile, focus, ratio):
        if (
            not isinstance(focus, (tuple, list))
            or not all(isinstance(v, str) for v in focus)
            or len(focus) > 3
        ):
            raise ValueError("请选择至多三种方法")
        return {"profile": preference(profile), "focus": list(dict.fromkeys(focus)), "ratio": ratio}

    def start(
        self,
        topic,
        n=3,
        token=None,
        *,
        wait=False,
        profile=None,
        focus=(),
        ratio="",
        materials=None,
        space="local",
    ):
        options = self.options(profile, focus, ratio)
        topic = validate(topic, n)
        token = secrets.token_hex(16) if token is None else token
        inputs = materials or {"intro": "", "products": [], "images": []}
        key = topic_key(topic)
        # 同一题与原始资料共用去重记录。调整建议仍是本次请求的一部分，不能跨空间或串稿。
        identity = {k: v for k, v in inputs.items() if k != "iteration"}
        if space != "local" or any(identity.values()):
            key = hashlib.sha256(pack([space, key, identity]).encode()).hexdigest()[:32]
        if self.writer is None:
            options["materials"] = inputs
        with self.store.transaction():
            existing = self._check(token)
            if existing:
                s = self.store.session(existing["sid"])
                if (
                    s["key"] != key
                    or s["topic"] != topic
                    or s["n"] != n
                    or any(s.get(k, "") != v for k, v in options.items())
                ):
                    raise Busy("本次标识已用于另一份需求")
                return self.status(token)
            if self.store.first("SELECT 1 FROM guided WHERE token=?", (token,)):
                raise Busy("这个任务标识已经用于分步写作")
            self._capacity(key)
            r = self.flow.open(topic, n, key, kind="auto", **options)
            now = int(time.time())
            self.store.rows(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)",
                (token, r["session"], key, "queued", self.owner, now, now, ""),
            )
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
        return with_checks(result, s.get("previous", ()), intro=s.get("materials", {}).get("intro", ""))

    def guide(self, topic, n, token, *, profile=None, focus=(), ratio=""):
        """同一次点击或断线重发始终对应同一份分步稿，不启动自动写手。"""
        options = self.options(profile, focus, ratio)
        topic = validate(topic, n)
        if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
            raise ValueError("请提供有效的分步写作标识")
        with self.store.transaction():
            if self._check(token):
                raise Busy("这个任务标识已经用于自动写作")
            old = self.store.first("SELECT sid FROM guided WHERE token=?", (token,))
            if old:
                s = self.store.session(old["sid"])
                if (
                    s["topic"] != topic
                    or s["n"] != n
                    or any(s.get(k, "") != v for k, v in options.items())
                ):
                    raise Busy("这次提交已用于另一份需求，请刷新后再试")
                return self.sheet(s["id"])
            r = self.flow.open(topic, n, **options)
            self.store.rows("INSERT INTO guided VALUES(?,?)", (token, r["session"]))
            return self.sheet(r["session"])

    @staticmethod
    def revision(s):
        return s["stage"] + ("-2" if s.get("revised") else "-1")

    def sheet(self, sid, *, revision=None, answers=None):
        if not isinstance(sid, str) or not re.fullmatch("[0-9a-f]{32}", sid):
            raise ValueError("请提供有效的会话编号")
        with self.store.transaction():
            s = self.store.session(sid)
            if revision is not None or answers is not None:
                if not isinstance(answers, dict):
                    raise ValueError("请提交当前任务的 JSON 对象")
                if revision != self.revision(s) or s["stage"] == "完成":
                    raise Busy("步骤或轮次已变化，请重新打开")
                try:
                    size = len(pack(answers).encode())
                except (ValueError, RecursionError):
                    raise ValueError("答案中有不能保存的字符或数值") from None
                if size > 96 * 1024:
                    raise ValueError("请把本步回答精简至 96 KiB 以内")
            result = self.step(sid, answers)
            saved = self.store.session(sid)
            if not result.get("done"):
                result["templates"] = form_templates(saved, result["tasks"])
            return {**result, "revision": self.revision(saved)}

    def select(self, sid, number):
        """同一交付最多采纳一条。改选不记为反对，撤回同步减少所有记功。"""
        if type(number) is not int or not 0 <= number <= 3:
            raise ValueError("请给交付路径编号，撤销用 0")
        with self.store.transaction():
            s = self.store.session(sid)
            if s["stage"] != "完成":
                raise ValueError("请等待交稿")
            paths = {p["no"]: p for p in s["trail"]}
            if number and number not in paths:
                raise ValueError("没有这条已交付的路径")
            changed = False
            for n in paths:
                result = self.flow.feedback(f"{sid}-{n}", True if n == number else None)
                changed = changed or result["changed"]
            both = {family(v["post"]) for v in paths.values()} == {"稳", "奇"}
            return {
                "ok": True,
                "changed": changed,
                "ratings": self.store.ratings(sid),
                "preference": family(paths[number]["post"]) if number and both else "",
            }

    def dispatch(self, token, wait):
        task = self.workers.submit(self._execute, token)
        if wait:
            task.result()
        return self.status(token)

    def auto_answer(self, sid, tasks, check):
        check()
        if self.writer:
            return self.writer(tasks)
        return self.assignments.answer(sid, tasks, check)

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

            self.runner(self.flow, r, lambda tasks: self.auto_answer(job["sid"], tasks, check))
            with self.store.transaction():
                stopped = self._job(token)["state"] == "stopping"
                self._set(token, "done")
                if self.on_done and not stopped:
                    try:
                        self.on_done(token)
                    except Exception as exc:
                        LOG.warning("推荐稿未自动出图 %s", type(exc).__name__)
                        self._set(
                            token, "done", "方案已完成。未能自动生图，请确认当前方案后选择一稿生图。"
                        )
        except Cancelled:
            self._set(token, "stopped")
        except codex_client.ProviderError as exc:
            self._set(token, "failed", str(exc))
        except ValueError as exc:
            if isinstance(exc, Rejected):
                self.assignments.invalidate(self._job(token)["sid"], exc.tasks)
            self._set(token, "failed", "本步的交稿未通过核对。已保留前面的结果，可以继续。")
        except Exception as exc:
            LOG.error("终止写作任务 %s", type(exc).__name__)
            self._set(token, "failed", "本步未能完成。已经写好的部分会保留，可稍后继续。")

    def status(self, token):
        with self.store.transaction():
            job = self._job(token)
            s = self.store.session(job["sid"])
            result = {
                "token": token,
                "session": s["id"],
                "state": job["state"],
                "stage": s["stage"],
                "topic": s["topic"],
                "ratio": s.get("ratio", ""),
                "focus": s.get("focus", []),
                "n": s["n"],
                "created": job["created"],
                "updated": job["updated"],
                "error": job["error"],
                "completed": self.stages.index(s["stage"]),
                "read": s.get("read"),
                "posts": [p["post"] for p in s["paths"]],
                "network": self.assignments.trace(s, job["state"]),
                "materials": s.get("materials", {}),
            }
            if job["state"] == "done":
                result["result"] = self.finished(s, self.flow.output(s))
            return result

    def find_methods(self, topic, n=5, layer="", prioritize=False):
        lookup_rank.resources()  # 读取文件与建索引放在会话锁外。
        with self.store.mutex:
            net = self.flow.net
            net.refresh()
            return lookup_rank.lookup(net, topic, n, layer, prioritize)

    def health(self):
        if self.active():
            self.recover()
        n = self.flow.net
        ready, model = codex_client.health()
        return {
            "ok": True,
            "model": model,
            "ready": ready,
            "active": len(self.active()) + self.illustrations.recover(),
            "guided": True,
            "posts": len(n.posts),
            "items": len(n.items),
            "links": len(n.links),
        }
