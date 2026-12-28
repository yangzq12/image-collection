"""方案工作区。用户稿、参考、写作任务和采用状态共享一份事务库。"""

import json
import re
import secrets
import time

from catalog import clean, integer, strings
from revision import RATIOS, proof
from runtime import ACTIVE, Busy
from storage import pack

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
 id TEXT PRIMARY KEY, revision INTEGER NOT NULL, updated INTEGER NOT NULL,
 archived INTEGER NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_update ON projects(archived,updated DESC);
CREATE TABLE IF NOT EXISTS project_runs(
 token TEXT PRIMARY KEY REFERENCES jobs(token), project TEXT NOT NULL REFERENCES projects(id),
 original TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_project ON project_runs(project);
"""
FIELDS = {
    "topic": 800,
    "title": 80,
    "picture": 1000,
    "line": 500,
    "design": 1800,
    "confirm": 800,
    "ratio": 5,
}
ID = re.compile("[a-f0-9]{32}")


def identifier(raw):
    if not isinstance(raw, str) or not ID.fullmatch(raw):
        raise ValueError("无效的编号")
    return raw


def as_idea(record):
    return {
        "创意": {"画面": record["picture"], "主要的一句字": record["line"]},
        "元素": {"方案": {"岗位": "构图与表现", "决定": record["design"]}} if record["design"] else {},
        "表现": {},
        "发布前核对": record["confirm"],
    }


def proposal(result, number):
    idea = next((i for i in result["ideas"] if i["编号"] == result["session"] + "-" + str(number)), None)
    if not idea:
        raise ValueError("没有找到所选稿件")
    lines = [v["岗位"] + "　" + v["决定"] for k in ("元素", "表现") for v in idea[k].values()]
    return {
        "picture": idea["创意"]["画面"],
        "line": idea["创意"]["主要的一句字"],
        "design": "\n".join(lines),
        "confirm": idea["发布前核对"],
    }


class Studio:
    def __init__(self, catalog):
        self.library = catalog
        self.rt = catalog.rt
        self.db = catalog.db
        with self.db.mutex:
            self.db.conn.executescript(SCHEMA)

    def _body(self, body):
        data = {k: clean(body.get(k, ""), n, required=k == "topic") for k, n in FIELDS.items()}
        if data["ratio"] not in RATIOS:
            raise ValueError("请选择有效的画幅")
        data["methods"] = strings(body.get("methods", []), 3)
        data["images"] = strings(body.get("images", []), 8)
        self.library.refresh()
        if not set(data["methods"]) <= self.library.methods.keys():
            raise ValueError("请检查选用的方法")
        if not set(data["images"]) <= self.library.rows.keys():
            raise ValueError("参考图片不存在")
        return data

    def preview(self, body):
        data = self._body(body)
        previous_line = self._get(body["id"])["line"] if body.get("id") else data["line"]
        result = proof(data["topic"], as_idea(data), data["ratio"], previous_line)
        prompt = result["prompt"]
        if not data["picture"]:
            prompt = "需求\n" + data["topic"]
            if data["ratio"]:
                prompt += "\n画幅　" + data["ratio"]
            for key, label in [("line", "主文案"), ("design", "构图与表现"), ("confirm", "制作前核对")]:
                if data[key]:
                    prompt += "\n" + label + "　" + data[key]
        if data["methods"]:
            prompt += "\n\n设计方法\n" + "\n".join(
                self.library.names[k] + "　" + self.library.methods[k]["why"] for k in data["methods"]
            )
        if data["images"]:
            prompt += "\n\n参考图（仅供站内查阅）\n" + "\n".join(
                self.library.rows[k]["title"] + "　" + k for k in data["images"]
            )
        return {"prompt": prompt, "notes": result["notes"], "complete": bool(data["picture"])}

    def _get(self, key):
        row = self.db.first("SELECT * FROM projects WHERE id=?", (identifier(key),))
        if not row:
            raise KeyError("没有找到这个方案")
        return {
            **json.loads(row["body"]),
            "id": key,
            "revision": row["revision"],
            "archived": bool(row["archived"]),
            "updated": row["updated"],
        }

    def _public(self, record):
        return {
            **record,
            "references": [self.library.rows[k] for k in record["images"] if k in self.library.rows],
        }

    def get(self, key):
        self.library.refresh()
        with self.db.transaction():
            data = self._get(key)
            runs = self.db.rows(
                """SELECT j.token, j.state, j.sid, j.created, j.error, s.phase,
                          json_extract(s.body,'$.topic') AS topic,
                          json_array_length(s.body,'$.paths') AS count
                          FROM project_runs r JOIN jobs j USING(token) JOIN sessions s ON j.sid=s.sid
                          WHERE r.project=? ORDER BY j.created DESC,j.rowid DESC""",
                (key,),
            )
            return {**self._public(data), "runs": [dict(r) for r in runs]}

    def recent(self, query="", archived=False, offset=0):
        query = clean(query, 200)
        if type(archived) is not bool:
            raise ValueError("归档筛选无效")
        integer(offset, 0, 1_000_000)
        self.library.refresh()
        rows = self.db.rows(
            """SELECT p.*,
                  (SELECT j.state FROM jobs j JOIN project_runs r ON j.token=r.token WHERE r.project=p.id
                    ORDER BY j.created DESC,j.rowid DESC LIMIT 1) AS state
                FROM projects p WHERE archived=? AND
                (instr(lower(json_extract(p.body,'$.title')),lower(?)) OR instr(lower(json_extract(p.body,'$.topic')),lower(?)))
                ORDER BY updated DESC,p.rowid DESC LIMIT 25 OFFSET ?""",
            (archived, query, query, offset),
        )
        results = []
        for row in rows[:24]:
            data = json.loads(row["body"])
            images = data["images"]
            results.append(
                {
                    "id": row["id"],
                    "revision": row["revision"],
                    "updated": row["updated"],
                    "state": row["state"],
                    "archived": bool(row["archived"]),
                    "title": data["title"],
                    "topic": data["topic"],
                    "picture": data["picture"][:140],
                    "images": len(images),
                    "methods": len(data["methods"]),
                    "cover": self.library.rows.get(images[0]) if images else None,
                }
            )
        return {"projects": results, "more": len(rows) > 24}

    def _check(self, body, allow_archive=False):
        r = self._get(body.get("id"))
        if r["revision"] != integer(body.get("revision"), 1, 2**31):
            raise Busy("其他窗口已更新这份方案。请保留当前文字，重新打开或另存一份。")
        if r["archived"] and not allow_archive:
            raise Busy("请先从归档中恢复这份方案")
        return r

    def _write(self, data):
        row = {k: data[k] for k in (*FIELDS, "methods", "images")}
        if data.get("adoption"):
            row["adoption"] = data["adoption"]
        self.db.rows(
            """INSERT INTO projects VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
             revision=excluded.revision,updated=excluded.updated,archived=excluded.archived,body=excluded.body""",
            (
                data["id"],
                data["revision"] + 1,
                time.time_ns() // 1000000,
                int(data["archived"]),
                pack(row),
            ),
        )

    def save(self, body):
        data = self._body(body)
        with self.db.transaction():
            if "id" in body:
                record = self._check(body)
            else:
                record = {"id": secrets.token_hex(16), "archived": False, "revision": 0}
            self._write({**record, **data})
        return self.get(record["id"])

    def archive(self, body):
        with self.db.transaction():
            record = self._check(body, True)
            if type(body.get("archived")) is not bool:
                raise ValueError("请选择归档或恢复")
            if body["archived"] and any(r["state"] in ACTIVE for r in self._runs(record["id"])):
                raise Busy("请先结束正在进行的写作")
            self._write({**record, "archived": body["archived"]})
        return self.get(record["id"])

    def _runs(self, key):
        return self.db.rows(
            "SELECT j.state,j.token FROM project_runs r JOIN jobs j USING(token) WHERE r.project=?",
            (key,),
        )

    def _run(self, key, token):
        row = self.db.first(
            """SELECT j.sid,j.state,r.original FROM project_runs r JOIN jobs j USING(token)
                         WHERE r.project=? AND r.token=?""",
            (identifier(key), identifier(token)),
        )
        if not row:
            raise KeyError("未找到本方案的任务")
        return row

    def generate(self, body):
        if body.get("paid") is not True:
            raise ValueError("需要明确确认本次付费写作")
        token = identifier(body.get("token"))
        n = integer(body.get("n", 3), 1, 3)
        with self.db.transaction():
            record = self._check(body)
            existing = self.db.first("SELECT project FROM project_runs WHERE token=?", (token,))
            if existing and existing["project"] != record["id"]:
                raise Busy("任务编号已被其他方案使用")
            if not existing and self.db.first("SELECT 1 FROM jobs WHERE token=?", (token,)):
                raise Busy("这个编号已经被其他任务使用")
            if not existing:
                latest = self.db.first(
                    "SELECT token FROM project_runs WHERE project=? ORDER BY rowid DESC LIMIT 1",
                    (record["id"],),
                )
                if body.get("previous") != (latest[0] if latest else None):
                    raise Busy("方案已有新的写作记录，请刷新查看交稿或进度")
            self._available(record["id"], token)
            job = self.rt.start(
                record["topic"], n, token, profile=body.get("profile"), focus=record["methods"]
            )
            if not existing:
                self.db.rows(
                    "INSERT INTO project_runs VALUES(?,?,?)", (token, record["id"], pack(record))
                )
            return job

    def _available(self, project, token):
        if any(r["state"] in ACTIVE and r["token"] != token for r in self._runs(project)):
            raise Busy("这个方案已有任务正在写作")

    def control(self, body):
        token = body.get("token")
        row = self._run(body.get("id"), token)
        op = body.get("action")
        if op == "status":
            return self.rt.status(token)
        if op == "stop":
            return self.rt.stop(token)
        if op == "retry" and body.get("paid") is True:
            with self.db.transaction():
                current = self._check(body)
                original = json.loads(row["original"])
                if current["topic"] != original["topic"] or current["methods"] != original["methods"]:
                    raise Busy("需求或方法已有修改，请按新内容重新生成")
                self._available(current["id"], token)
                return self.rt.retry(token)
        raise ValueError("请检查任务操作和付费确认")

    def adopt(self, body):
        token = body.get("token")
        number = integer(body.get("number"), 0, 3)
        with self.db.transaction():
            record = self._check(body)
            run = self._run(record["id"], token)
            if run["state"] != "done":
                raise Busy("请等待交稿")
            result = self.rt.step(run["sid"])
            if number:
                if json.loads(run["original"])["topic"].split() != record["topic"].split():
                    raise Busy("原始需求已经改变，不能直接替换当前画面")
                adopted = proposal(result, number)
                record.update(adopted)
                record["adoption"] = {"token": token, "number": number}
            elif record.get("adoption", {}).get("token") == token:
                record.pop("adoption")
            selected = self.rt.select(run["sid"], number)
            self._write(record)
        return {"project": self.get(record["id"]), "choice": selected}
