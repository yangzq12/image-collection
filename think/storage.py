"""思路会话、使用记录和评价。网页、HTTP MCP 和标准输入输出 MCP 共用同一个事务库。"""

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path


class Busy(RuntimeError):
    pass


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    sid TEXT PRIMARY KEY, topic_key TEXT NOT NULL, phase TEXT NOT NULL, kind TEXT NOT NULL,
    created INTEGER NOT NULL, updated INTEGER NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS recent ON sessions(phase, updated DESC);
CREATE TABLE IF NOT EXISTS history (
    sid TEXT PRIMARY KEY, topic_key TEXT NOT NULL, created INTEGER NOT NULL, paths TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS same_topic ON history(topic_key, created);
CREATE TABLE IF NOT EXISTS votes (
    idea TEXT PRIMARY KEY, good INTEGER NOT NULL CHECK(good IN (0,1)), updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, created INTEGER NOT NULL, event TEXT NOT NULL, subject TEXT NOT NULL, change TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS learned (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, body TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path=None):
        self.file = Path(path).resolve() if path else None
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(self.file, os.O_WRONLY | os.O_CREAT, 0o600))
        self.mutex = threading.RLock()
        self.conn = sqlite3.connect(
            self.file or ":memory:", isolation_level=None, timeout=15, check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.file:
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)

    def close(self):
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None

    __del__ = close

    @contextmanager
    def transaction(self):
        """仅在程序挑选、校验和写入时持有事务。调用模型期间不占数据库写锁。"""
        with self.mutex:
            if self.conn.in_transaction:
                yield self
                return
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise

    def rows(self, query, args=()):
        with self.mutex:
            return self.conn.execute(query, args).fetchall()

    def first(self, query, args=()):
        with self.mutex:
            return self.conn.execute(query, args).fetchone()

    def get(self, name, default=None):
        row = self.first("SELECT value FROM kv WHERE name=?", (name,))
        return json.loads(row[0]) if row is not None else default

    def set(self, name, value):
        self.rows(
            "INSERT INTO kv(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (name, pack(value)),
        )

    def mark_task(self, project, token, *, painting):
        """仅在接受新操作的事务内调用。重发同一请求、看进度或完成回调均不改变排序。"""
        self.rows(
            """INSERT INTO project_activity (project,token,painting,requested) VALUES (?,?,?,?)
               ON CONFLICT(project) DO UPDATE SET token=excluded.token,painting=excluded.painting,
               requested=excluded.requested""",
            (project, token, int(painting), time.time_ns() // 1_000_000),
        )

    def save(self, session):
        now = int(time.time())
        self.rows(
            """INSERT INTO sessions VALUES(?,?,?,?,?,?,?)
                     ON CONFLICT(sid) DO UPDATE SET phase=excluded.phase, updated=excluded.updated, body=excluded.body""",
            (
                session["id"],
                session["key"],
                session["stage"],
                session.get("kind", "step"),
                now,
                now,
                pack(session),
            ),
        )

    def session(self, sid):
        if not isinstance(sid, str) or len(sid) > 64:
            raise KeyError("没有这个会话")
        row = self.first("SELECT body FROM sessions WHERE sid=?", (sid,))
        if row is None:
            raise KeyError("没有这个会话")
        return json.loads(row[0])

    def add_paths(self, sid, key, paths):
        with self.mutex:
            result = self.conn.execute(
                "INSERT OR IGNORE INTO history VALUES(?,?,?,?)",
                (sid, key, int(time.time()), pack(paths)),
            )
            return result.rowcount > 0

    def past(self, key):
        rows = self.rows("SELECT paths FROM history WHERE topic_key=? ORDER BY created,rowid", (key,))
        return [path for row in rows for path in json.loads(row[0])]

    def history_size(self):
        return self.first("SELECT count(DISTINCT topic_key) FROM history")[0]

    def ratings(self, sid):
        return {
            row["idea"]: bool(row["good"])
            for row in self.rows(
                "SELECT idea,good FROM votes WHERE idea BETWEEN ? AND ?", (sid + "-1", sid + "-9")
            )
        }

    def vote(self, idea):
        row = self.first("SELECT good FROM votes WHERE idea=?", (idea,))
        return None if row is None else bool(row[0])

    def rate(self, idea, good):
        if good is None:
            self.rows("DELETE FROM votes WHERE idea=?", (idea,))
        else:
            self.rows("INSERT OR REPLACE INTO votes VALUES(?,?,?)", (idea, int(good), int(time.time())))

    def log(self, event, subject, **change):
        self.rows(
            "INSERT INTO audit(created,event,subject,change) VALUES(?,?,?,?)",
            (int(time.time()), event, subject, pack(change)),
        )
