"""方案工作区。用户稿、参考、写作任务和采用状态共享一份事务库。"""

import json
import re
import secrets
import time
from copy import copy

import handoff
import materials
import record_files
import recording
from catalog import clean, integer, strings
from quality import production_slots
from revision import RATIOS, proof
from runtime import ACTIVE, Busy
from storage import pack
from worklog import writing_records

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
CREATE TABLE IF NOT EXISTS project_activity(
 project TEXT PRIMARY KEY REFERENCES projects(id), token TEXT NOT NULL,
 painting INTEGER NOT NULL, requested INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS project_spaces(
 id TEXT PRIMARY KEY REFERENCES projects(id), space TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_space ON project_spaces(space);
INSERT OR IGNORE INTO project_spaces SELECT id,'local' FROM projects;
CREATE TABLE IF NOT EXISTS shared_plans(
 key TEXT PRIMARY KEY, project TEXT UNIQUE NOT NULL REFERENCES projects(id),
 revision INTEGER NOT NULL, snapshot TEXT NOT NULL
);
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
    lines = [v["岗位"] + "　" + v["决定"] for v in production_slots(idea)]
    return {
        "picture": idea["创意"]["画面"],
        "line": idea["创意"]["主要的一句字"],
        "design": "\n".join(lines),
        "confirm": idea["发布前核对"],
    }


class Studio:
    def __init__(self, catalog):
        self.space = "local"
        self.library = catalog
        self.rt = catalog.rt
        self.db = catalog.db
        self.rt.assignments.catalog = catalog
        self.rt.on_done = self._fulfill
        with self.db.mutex:
            self.db.conn.executescript(SCHEMA + materials.SCHEMA)

    def in_space(self, space):
        """每个请求有自己的范围，不能把访问者写在共用的服务对象上。"""
        personal = copy(self)
        personal.space = space
        return personal

    def _body(self, body):
        data = {k: clean(body.get(k, ""), n, required=k == "topic") for k, n in FIELDS.items()}
        data["intro"] = clean(body.get("intro", ""), 6000)
        data["products"] = materials.validate(self.db, self.space, body.get("products", []))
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
        result = proof(data["topic"], as_idea(data), data["ratio"], previous_line, intro=data["intro"])
        prompt = result["prompt"]
        if not data["picture"]:
            prompt = "需求\n" + data["topic"]
            if data["ratio"]:
                prompt += "\n画幅　" + data["ratio"]
            for key, label in [("line", "主文案"), ("design", "构图与表现"), ("confirm", "制作前核对")]:
                if data[key]:
                    prompt += "\n" + label + "　" + data[key]
        # 复制制作文字时不把站内图片编号或方法说明当作上版文字。
        instructions = prompt
        if data["title"]:
            prompt = data["title"] + "\n\n" + prompt
        if data["methods"]:
            prompt += "\n\n设计方法\n" + "\n\n".join(
                self.library.names[k] + "　" + self.library.methods[k]["how"] + "\n#method/" + k
                for k in data["methods"]
            )
        if data["images"]:
            prompt += "\n\n参考图（站内查阅）\n" + "\n\n".join(
                self.library.rows[k]["title"] + "\n#photo/" + k for k in data["images"]
            )
        return {
            "prompt": prompt,
            "instructions": instructions,
            "notes": result["notes"],
            "complete": bool(data["picture"]),
        }

    def _get(self, key):
        row = self.db.first(
            "SELECT p.* FROM projects p JOIN project_spaces s USING(id) WHERE p.id=? AND s.space=?",
            (identifier(key), self.space),
        )
        if not row:
            raise KeyError("没有找到这个方案")
        return {
            "intro": "",
            "products": [],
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
                          json_extract(s.body,'$.ratio') AS ratio,
                          json_extract(s.body,'$.focus') AS focus,
                          json_extract(r.original,'$.draw') AS draw,
                          json_extract(s.body,'$.materials.iteration.adjustment') AS adjustment,
                          r.original,
                          json_array_length(s.body,'$.paths') AS count
                          FROM project_runs r JOIN jobs j USING(token) JOIN sessions s ON j.sid=s.sid
                          WHERE r.project=? ORDER BY j.created DESC,j.rowid DESC""",
                (key,),
            )
            link = self.db.first("SELECT key,revision FROM shared_plans WHERE project=?", (key,))
            latest = self.db.first("SELECT token,painting FROM project_activity WHERE project=?", (key,))
            return {
                **self._public(data),
                "latestTask": {"token": latest["token"], "painting": bool(latest["painting"])}
                if latest
                else None,
                "runs": [
                    {
                        **{k: r[k] for k in r.keys() if k != "original"},
                        "focus": json.loads(r["focus"] or "[]"),
                        "matches": self._same_brief(data, json.loads(r["original"])),
                        "draw": bool(r["draw"]),
                    }
                    for r in runs
                ],
                "share": dict(link) if link else None,
                "art": self.rt.illustrations.list(key, self.space),
            }

    def share(self, body):
        """只分享明确选定的一个版本，后续编辑、偏好和写作记录均留在原方案。"""
        with self.db.transaction():
            record = self._check(body, True)
            project = record["id"]
            link = self.db.first("SELECT key FROM shared_plans WHERE project=?", (project,))
            if "previous" in body and body["previous"] != (link["key"] if link else None):
                raise Busy("另一个窗口已更改分享状态，请重新打开方案核对")
            if body.get("publish") is False:
                self.db.rows("DELETE FROM shared_plans WHERE project=?", (project,))
                return {"key": None}
            if body.get("publish") is not True or record["archived"]:
                raise ValueError("请确认要分享的方案")
            snapshot = {k: record[k] for k in (*FIELDS, "methods", "images")}
            key = link["key"] if link else secrets.token_hex(16)
            self.db.rows(
                """INSERT INTO shared_plans VALUES(?,?,?,?) ON CONFLICT(project) DO UPDATE SET
                revision=excluded.revision, snapshot=excluded.snapshot""",
                (key, project, record["revision"], pack(snapshot)),
            )
            return {"key": key, "revision": record["revision"]}

    def shared(self, key):
        row = self.db.first("SELECT snapshot FROM shared_plans WHERE key=?", (identifier(key),))
        if not row:
            raise KeyError("分享已取消，或链接不完整")
        self.library.refresh()
        return self._public(json.loads(row["snapshot"]))

    def list_plans(self, body):
        return self.recent(
            body.get("query", ""),
            body.get("archived", False),
            body.get("offset", 0),
            include_ideas=body.get("includeIdeas", False),
        )

    def progress(self, body):
        """仅返回本浏览器请求的方案进度，不随每次轮询重发需求、参考图和历史稿。"""
        ids = [identifier(k) for k in strings(body.get("ids"), 24)]
        rows = self.db.rows(
            """SELECT p.id, p.revision, j.state, s.phase,
                      a.state AS painting, a.phase AS paintPhase,
                      CASE WHEN j.state='done' THEN json_array_length(s.body,'$.paths') ELSE 0 END AS directions,
                      (SELECT count(*) FROM illustrations img
                         WHERE img.project=p.id AND img.content IS NOT NULL) AS finishedImages,
                      CASE WHEN h.project IS NOT NULL THEN h.painting
                           WHEN j.token IS NULL THEN a.token IS NOT NULL
                           WHEN a.token IS NULL THEN 0
                           ELSE a.created >= j.created END AS painted,
                      CASE WHEN h.painting=1 AND a.content IS NOT NULL THEN a.token ELSE
                       (SELECT pic.token FROM illustrations pic WHERE pic.project=p.id
                         AND pic.content IS NOT NULL ORDER BY pic.created DESC,pic.rowid DESC LIMIT 1) END AS art
                  FROM project_spaces ps JOIN projects p ON p.id=ps.id
                  LEFT JOIN project_activity h ON h.project=p.id
                  LEFT JOIN jobs j ON j.token=CASE WHEN h.painting=0 THEN h.token ELSE (
                      SELECT run.token FROM project_runs run JOIN jobs task USING(token)
                      WHERE run.project=p.id
                      ORDER BY (task.state IN ('queued','running','stopping')) DESC,
                               task.created DESC,task.rowid DESC LIMIT 1) END
                  LEFT JOIN sessions s ON s.sid=j.sid
                  LEFT JOIN illustrations a ON a.token=CASE WHEN h.painting=1 THEN h.token ELSE (
                      SELECT token FROM illustrations WHERE project=p.id
                      ORDER BY (state IN ('queued','running','stopping')) DESC,
                               created DESC,rowid DESC LIMIT 1) END
                  WHERE ps.space=? AND p.id IN (SELECT value FROM json_each(?))""",
            (self.space, pack(ids)),
        )
        return {"projects": [{**dict(row), "painted": bool(row["painted"])} for row in rows]}

    def _idea_matches(self, query, archived):
        """每个方案只显示最近一条命中的交付。搜索范围限当前空间中可回看的画面、文案和调整。"""
        rows = self.db.rows(
            """WITH texts AS (
                SELECT p.id, r.token, r.rowid AS run, json_extract(path.value,'$.no') AS number,
                       json_extract(path.value,'$.idea.picture') AS picture,
                       json_extract(path.value,'$.idea.line') AS headline,
                       json_extract(t.body,'$.materials.iteration.adjustment') AS adjustment
                  FROM project_spaces s JOIN projects p USING(id)
                  JOIN project_runs r ON r.project=p.id
                  JOIN jobs j USING(token) JOIN sessions t ON t.sid=j.sid
                  JOIN json_each(t.body,'$.paths') path
                 WHERE s.space=? AND p.archived=? AND j.state='done')
               SELECT * FROM texts WHERE instr(lower(picture),lower(?))
                  OR instr(lower(headline),lower(?)) OR instr(lower(adjustment),lower(?))
               ORDER BY run DESC, number""",
            (self.space, archived, query, query, query),
        )
        matches = {}
        term = re.compile(re.escape(query), re.IGNORECASE)
        for row in rows:
            if row["id"] in matches:
                continue
            for key, label in (("headline", "文案"), ("picture", "画面"), ("adjustment", "调整要求")):
                text = row[key] or ""
                if hit := term.search(text):
                    a, b = hit.span()
                    matches[row["id"]] = {
                        "token": row["token"],
                        "number": row["number"],
                        "field": label,
                        "before": ("…" if a > 12 else "") + text[max(0, a - 12) : a],
                        "term": hit[0],
                        "after": text[b : b + 36] + ("…" if len(text) > b + 36 else ""),
                    }
                    break
        return matches

    @staticmethod
    def _quote(data, row, state):
        """无图时才给封面带一句话。手稿优先，不把换题前的文字放到新题上。"""
        if data["images"] or data.get("products") or state["art"]:
            return None
        line, scene = data["line"], data["picture"]
        number = None
        if not line and not scene and row["delivered"]:
            paths, order = json.loads(row["delivered"])
            by_number = {path["no"]: path["idea"] for path in paths or []}
            if by_number:
                number = next(
                    (r["no"] for r in order or [] if r["no"] in by_number), next(iter(by_number))
                )
                idea = by_number[number]
                line, scene = idea["line"], idea["picture"]
        if not line and not scene:
            return None
        return {
            "number": number,
            "field": "主文案" if line else "画面构想",
            "text": (line or scene)[:72],
        }

    def recent(self, query="", archived=False, offset=0, *, include_ideas=False):
        query = clean(query, 200)
        if type(archived) is not bool:
            raise ValueError("归档筛选无效")
        if type(include_ideas) is not bool:
            raise ValueError("请检查搜索范围")
        integer(offset, 0, 1_000_000)
        self.library.refresh()
        matches = self._idea_matches(query, archived) if query and include_ideas else {}
        counts = {
            bool(r["archived"]): r["num"]
            for r in self.db.rows(
                """SELECT archived, count(*) AS num FROM projects JOIN project_spaces USING(id)
               WHERE space=? GROUP BY archived""",
                (self.space,),
            )
        }
        rows = self.db.rows(
            """SELECT p.*, x.revision AS shared, json_extract(t.body,'$.intake.subject') AS subject,
                       max(p.updated, coalesce(h.requested,0)) AS touched,
                       CASE WHEN j.state='done' AND json_array_length(p.body,'$.images')=0
                            AND coalesce(json_array_length(p.body,'$.products'),0)=0
                            AND json_extract(latest.original,'$.ratio')=json_extract(p.body,'$.ratio')
                            AND json_extract(latest.original,'$.images')=json_extract(p.body,'$.images')
                            AND json_extract(latest.original,'$.methods')=json_extract(p.body,'$.methods')
                         THEN json_extract(t.body,'$.paths','$.order') END AS delivered
                FROM projects p JOIN project_spaces s USING(id)
                LEFT JOIN shared_plans x ON x.project=p.id
                LEFT JOIN project_activity h ON h.project=p.id
                LEFT JOIN project_runs latest ON latest.token=CASE WHEN h.painting=0 THEN h.token ELSE (
                    SELECT r.token FROM project_runs r WHERE r.project=p.id ORDER BY r.rowid DESC LIMIT 1) END
                    AND json_extract(latest.original,'$.topic')=json_extract(p.body,'$.topic')
                    AND json_extract(latest.original,'$.products')=json_extract(p.body,'$.products')
                    AND json_extract(latest.original,'$.intro')=json_extract(p.body,'$.intro')
                LEFT JOIN jobs j ON j.token=latest.token
                LEFT JOIN sessions t ON t.sid=j.sid
                WHERE s.space=? AND archived=? AND
                (p.id IN (SELECT value FROM json_each(?)) OR instr(lower(json_extract(p.body,'$.title')||char(10)||json_extract(p.body,'$.topic')||
                    char(10)||json_extract(p.body,'$.picture')||char(10)||json_extract(p.body,'$.line')||
                    char(10)||json_extract(p.body,'$.design')||char(10)||json_extract(p.body,'$.confirm')||
                    char(10)||coalesce(json_extract(p.body,'$.intro'),'')||
                    char(10)||coalesce(json_extract(t.body,'$.intake.subject'),'')),lower(?)))
                ORDER BY touched DESC,p.rowid DESC LIMIT 25 OFFSET ?""",
            (self.space, archived, pack(list(matches)), query, offset),
        )
        status = self.progress({"ids": [row["id"] for row in rows[:24]]})
        states = {item["id"]: item for item in status["projects"]}
        results = []
        for row in rows[:24]:
            data = json.loads(row["body"])
            images = data["images"]
            results.append(
                {
                    **states[row["id"]],
                    **({"ideaMatch": matches[row["id"]]} if row["id"] in matches else {}),
                    "revision": row["revision"],
                    "updated": row["touched"],
                    "shared": row["shared"],
                    "archived": bool(row["archived"]),
                    "title": data["title"],
                    "subject": row["subject"] or "",
                    "quote": self._quote(data, row, states[row["id"]]),
                    "ratio": data["ratio"],
                    "topic": data["topic"],
                    "picture": data["picture"][:140],
                    "images": len(images),
                    "product": next(iter(data.get("products", [])), None),
                    "methods": len(data["methods"]),
                    "cover": self.library.rows.get(images[0]) if images else None,
                }
            )
        return {
            "projects": results,
            "more": len(rows) > 24,
            "open": counts.get(False, 0),
            "archived": counts.get(True, 0),
        }

    def _check(self, body, allow_archive=False):
        r = self._get(body.get("id"))
        if r["revision"] != integer(body.get("revision"), 1, 2**31):
            raise Busy("其他窗口已更新这份方案。请保留当前文字，重新打开或另存一份。")
        if r["archived"] and not allow_archive:
            raise Busy("请先从归档中恢复这份方案")
        return r

    def _write(self, data):
        row = {k: data[k] for k in (*FIELDS, "methods", "images", "intro", "products")}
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

    def photos(self, body):
        return materials.recent(self.db, self.space, body.get("offset", 0))

    def discard_photo(self, body):
        if body.get("confirmed") is not True:
            raise ValueError("请先确认要删除这张未使用的照片")
        return materials.discard(self.db, self.space, identifier(body.get("id")))

    def save(self, body):
        data = self._body(body)
        with self.db.transaction():
            # _body 中校验后，另一窗口可能刚刚清除了未使用的照片。
            materials.validate(self.db, self.space, data["products"])
            if "id" in body:
                record = self._check(body)
            else:
                record = {"id": secrets.token_hex(16), "archived": False, "revision": 0}
            if not record["revision"] or any(record[k] != v for k, v in data.items()):
                self._write({**record, **data})
            if "id" not in body:
                self.db.rows("INSERT INTO project_spaces VALUES(?,?)", (record["id"], self.space))
        return self.get(record["id"])

    def archive(self, body):
        with self.db.transaction():
            record = self._check(body, True)
            if type(body.get("archived")) is not bool:
                raise ValueError("请选择归档或恢复")
            if body["archived"] and any(r["state"] in ACTIVE for r in self._runs(record["id"])):
                raise Busy("请先结束正在进行的写作")
            if body["archived"] and self.rt.illustrations.active(record["id"]):
                raise Busy("请先结束正在进行的生图")
            if body["archived"]:
                if "shared" in body:
                    link = self.db.first(
                        "SELECT revision FROM shared_plans WHERE project=?", (record["id"],)
                    )
                    if link and link["revision"] != body["shared"]:
                        raise Busy("分享状态刚刚改变，请刷新后确认是否仍要归档")
                self.db.rows("DELETE FROM shared_plans WHERE project=?", (record["id"],))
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
                         JOIN project_spaces s ON s.id=r.project
                         WHERE r.project=? AND r.token=? AND s.space=?""",
            (identifier(key), identifier(token), self.space),
        )
        if not row:
            raise KeyError("未找到本方案的任务")
        return row

    def _materials(self, record, body):
        inputs = {k: record[k] for k in ("intro", "products", "images")}
        if "basedOn" not in body:
            if "number" in body or "adjustment" in body:
                raise ValueError("请指定要参考的创作记录和方向")
            return inputs
        source = identifier(body["basedOn"])
        number = integer(body.get("number"), 1, 3)
        adjustment = clean(body.get("adjustment", ""), 400)
        prior = self._run(record["id"], source)
        self._check_brief(record, prior)
        if prior["state"] != "done":
            raise Busy("请从已经交付的方向换个思路")
        selected = proposal(self.rt.step(prior["sid"]), number)
        # 只取实际交付的画面。没有补充时就自由发挥，避免上一稿预先限定方向。
        inputs["iteration"] = {
            "source": source,
            "number": number,
            "adjustment": adjustment,
            "reference": {k: selected[k] for k in ("picture", "line", "design")} if adjustment else {},
        }
        return inputs

    def generate(self, body):
        if body.get("confirmed") is not True:
            raise ValueError("请确认使用 Codex 生成图片思路")
        token = identifier(body.get("token"))
        n = integer(body.get("n", 3), 1, 3)
        draw = body.get("draw", False)
        if type(draw) is not bool:
            raise ValueError("请选择是否同时生成推荐稿图片")
        with self.db.transaction():
            record = self._check(body)
            existing = self.db.first("SELECT project,original FROM project_runs WHERE token=?", (token,))
            if existing and (
                existing["project"] != record["id"]
                or json.loads(existing["original"]).get("draw", False) != draw
            ):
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
            if not existing:
                self._limit_workspace()
            job = self.rt.start(
                record["topic"],
                n,
                token,
                profile=body.get("profile"),
                focus=record["methods"],
                ratio=record["ratio"],
                materials=self._materials(record, body),
                space=self.space,
            )
            if not existing:
                last = self.db.first(
                    "SELECT token FROM illustrations WHERE project=? ORDER BY rowid DESC LIMIT 1",
                    (record["id"],),
                )
                original = {**record, "draw": draw, "lastImage": last[0] if last else None}
                self.db.rows(
                    "INSERT INTO project_runs VALUES(?,?,?)", (token, record["id"], pack(original))
                )
                self.db.mark_task(record["id"], token, painting=False)
            return {**job, "draw": draw}

    def _limit_workspace(self):
        if self.db.first(
            """SELECT r.token FROM project_runs r JOIN jobs j USING(token)
                            JOIN project_spaces ps ON r.project=ps.id
                            WHERE ps.space=? AND j.state IN ('queued','running','stopping')""",
            (self.space,),
        ):
            raise Busy("你的另一个方案正在生成，请等它完成或先停止")

    def _available(self, project, token):
        if any(r["state"] in ACTIVE and r["token"] != token for r in self._runs(project)):
            raise Busy("这个方案已有任务正在写作")

    @staticmethod
    def _same_brief(record, original):
        return (
            original["topic"].split() == record["topic"].split()
            and original["methods"] == record["methods"]
            and original["ratio"] == record["ratio"]
            and original.get("intro", "") == record["intro"]
            and original.get("products", []) == record["products"]
            and original["images"] == record["images"]
        )

    def _check_brief(self, record, run):
        if not self._same_brief(record, json.loads(run["original"])):
            raise Busy("需求、素材、方法或画幅已变化，请先核对原稿，或按新内容写作")

    def control(self, body):
        token = body.get("token")
        row = self._run(body.get("id"), token)
        op = body.get("action")
        draw = json.loads(row["original"]).get("draw", False)
        if op == "status":
            return {**self.rt.status(token), "draw": draw}
        if op == "stop":
            return {**self.rt.stop(token), "draw": draw}
        if op == "retry" and body.get("confirmed") is True:
            with self.db.transaction():
                current = self._check(body)
                self._check_brief(current, row)
                self._available(current["id"], token)
                if row["state"] in ("failed", "stopped"):
                    self._limit_workspace()
                    self.db.mark_task(current["id"], token, painting=False)
                return {**self.rt.retry(token), "draw": draw}
        raise ValueError("请检查任务操作并确认使用 Codex")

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
                self._check_brief(record, run)
                adopted = proposal(result, number)
                record.update(adopted)
                record["adoption"] = {"token": token, "number": number}
            elif record.get("adoption", {}).get("token") == token:
                record.pop("adoption")
            selected = self.rt.select(run["sid"], number)
            self._write(record)
        return {"project": self.get(record["id"]), "choice": selected}

    def _fulfill(self, token):
        """仅在用户本次明确选择时，把实际优选的第一稿交给生图。刷新或恢复服务不会另发请求。"""
        run = self.db.first(
            """SELECT ps.space,r.original,j.sid FROM project_runs r JOIN jobs j USING(token)
                             JOIN project_spaces ps ON ps.id=r.project WHERE r.token=?""",
            (token,),
        )
        if not run:
            return
        original = json.loads(run["original"])
        if not original.get("draw"):
            return
        session = self.db.session(run["sid"])
        delivered = {p["no"] for p in session["paths"]}
        best = next((item["no"] for item in session["order"] if item["no"] in delivered), None)
        if best:
            self.in_space(run["space"]).paint(
                {
                    "id": original["id"],
                    "revision": original["revision"],
                    "token": token,
                    "source": token,
                    "number": best,
                    "confirmed": True,
                    "previous": original["lastImage"],
                }
            )

    def _draft(self, body, *, paint):
        """先核验所属项目和方向，历史稿按当时的素材准备；真正生图还要核对当前版本。"""
        source = identifier(body["source"]) if body.get("source") else ""
        number = integer(body.get("number", 0), 0, 3)
        if bool(number) != bool(source):
            raise ValueError("请从已交付的方向中选择一稿，或用当前手稿生图")
        current = (
            self._check(body, allow_archive=not paint)
            if paint or not source
            else self._get(body.get("id"))
        )
        if source:
            run = self._run(current["id"], source)
            if run["state"] != "done":
                raise Busy("请等待方案交付后再生图")
            if paint:
                self._check_brief(current, run)
            record = json.loads(run["original"])
            result = self.rt.step(run["sid"])
            idea = next((i for i in result["ideas"] if i["编号"] == f"{run['sid']}-{number}"), None)
            if not idea:
                raise ValueError("请选择一个已交付的方向")
            sheet = idea.get("制图")
            spec = {
                "instructions": idea["制作说明"],
                "sheet": sheet,
                "ratio": sheet["ratio"] if sheet else record["ratio"],
            }
            cases = self.db.session(run["sid"]).get("sources", [])
        else:
            record = current
            if not record["picture"]:
                raise ValueError("请先写下主画面，或从创作结果选择一稿")
            text = proof(
                record["topic"], as_idea(record), record["ratio"], record["line"], intro=record["intro"]
            )["prompt"]
            spec = {
                "instructions": text,
                "ratio": record["ratio"],
                "manual": {k: record[k] for k in ("topic", "picture", "line", "design", "confirm")},
            }
            cases = []
        spec["products"] = record.get("products", [])
        spec["note"] = clean(body.get("note", ""), 600)
        options = list(dict.fromkeys([*record.get("images", []), *(i["id"] for i in cases)]))
        return current, source, number, spec, options

    def _guide_options(self, keys, previous, spec):
        """改图或重试时先列出上次选定的实际附件。再次提交仍以这次逐张指定的用途为准。"""
        self.library.refresh()
        options = {}
        if previous:
            old = [im for im in spec.get("prepared", {}).get("images", []) if im["kind"] == "guide"]
            for index, image in enumerate(old, 1):
                key = image["key"]
                options[key] = {
                    "id": key,
                    "title": self.library.rows.get(key, {}).get("title") or "上一版的" + image["label"],
                    "saved": {
                        "art": previous,
                        "position": index,
                        "use": image["mode"],
                        "sha256": image["sha256"],
                    },
                }
        for key in keys:
            item = self.library.rows.get(key)
            if item and item["hasImage"] and key not in options:
                options[key] = {"id": key, "title": item["title"]}
        return list(options.values())

    def _guide(self, option):
        if saved := option.get("saved"):
            image = self.rt.illustrations.view(saved["art"], self.space, saved["position"])
            if recording.digest(image) != saved["sha256"]:
                raise Busy("先前的参考图与记录不一致，请先取消这张参考图。")
            return image
        return handoff.reference(self.library, option["id"])

    def _prepare(self, body, *, paint=False):
        art = self.rt.illustrations
        parent = identifier(body["parent"]) if body.get("parent") else ""
        record, source, number, spec, keys = self._draft(body, paint=paint)
        retry = identifier(body["retry"]) if body.get("retry") else ""
        previous = {}
        if parent:
            previous = art.require_parent(parent, self.space, record["id"], source, number, spec)
        if retry:
            previous = art.require_parent(
                retry, self.space, record["id"], source, number, spec, retry_parent=parent
            )
        options = self._guide_options(keys, retry or parent, previous)
        guides, extras = handoff.selected(body.get("guides", []), options, self._guide)
        spec["guides"] = guides
        uses = (spec.get("sheet") or {}).get("references", [])
        refs = [*recording.products(spec["products"], uses), *guides]
        files = [materials.image(self.db, self.space, k) for k in spec["products"]] + extras
        if parent:
            refs.append(recording.artwork(parent))
            files.append(art.view(parent, self.space))
        spec["prepared"] = handoff.compose(spec, refs, files)
        handoff.ensure(spec["prepared"], files, body.get("digest"))
        return record, source, number, spec, options, files, extras, parent

    def _art_input(self, body):
        token = identifier(body["art"])
        art = self.rt.illustrations
        row = art._find(token, self.space, "a.project,a.spec,a.parent")
        if row["project"] != identifier(body.get("id")):
            raise KeyError("这张图不属于本方案")
        spec = json.loads(row["spec"])
        if not spec.get("prepared"):
            raise KeyError("此历史成图未归档完整的生图请求，仍可查看原始制图说明。")
        files = art.inputs(token, self.space, spec, row["parent"])
        packet = spec["prepared"]
        handoff.ensure(packet, files, body.get("digest"))
        return packet, [], files

    def render_input(self, body, *, download=False):
        if body.get("art"):
            packet, options, files = self._art_input(body)
        else:
            _, _, _, spec, options, files, _, _ = self._prepare(body)
            packet = spec["prepared"]
        if download:
            return handoff.archive(packet, files)
        return {**packet, "available": options, "uses": {k: v[0] for k, v in handoff.USES.items()}}

    def render_files(self, body):
        return self.render_input(body, download=True)

    def traces(self, body):
        project = self._get(body.get("id"))
        source = identifier(body["source"]) if body.get("source") else ""
        calls = []
        if source:
            run = self._run(project["id"], source)
            calls = writing_records(self.db, run["sid"], active=run["state"] in ACTIVE)
        images = self.db.rows(
            "SELECT token,state,number FROM illustrations WHERE project=? AND source=? ORDER BY rowid",
            (project["id"], source),
        )
        for row in images:
            entries = recording.records(self.db, "art", row["token"], active=row["state"] in ACTIVE)
            for entry in entries:
                calls.append({**entry, "art": row["token"]})
        return {"version": recording.APP_VERSION, "calls": calls, "images": [dict(r) for r in images]}

    def record_files(self, body):
        # 项目和写作轮次从所属浏览器的数据库中查找，不接受外部指定的记录或文件路径。
        records = self.traces(body)
        if not records["calls"]:
            raise KeyError("这次还没有可导出的岗位记录")

        def read(call, info, position):
            art = self.rt.illustrations
            kind = info["kind"]
            if kind == "product":
                return materials.image(self.db, self.space, info["key"])
            if kind == "guide":
                return art.view(call["art"], self.space, position)
            if kind in ("parent", "review"):
                return art.view(info["key"], self.space)
            if kind == "image" and info["key"] == call["art"]:
                return art.file(call["art"], self.space, False)
            raise KeyError("本次记录中有找不到的附件")

        return record_files.archive(records, read)

    def paint(self, body):
        if body.get("confirmed") is not True:
            raise ValueError("请确认使用 Codex 生成图片")
        token = identifier(body.get("token"))
        record, source, number, spec, _, _, extras, parent = self._prepare(body, paint=True)
        with self.db.transaction():
            self._check(body)
            return self.rt.illustrations.start(
                record,
                self.space,
                token,
                source,
                number,
                spec,
                parent=parent,
                previous=body.get("previous"),
                guides=extras,
            )

    def painting(self, body):
        token = identifier(body.get("token"))
        info = self.rt.illustrations.status(token, self.space)
        if info["project"] != identifier(body.get("id")):
            raise KeyError("这张图不属于本方案")
        op = body.get("action")
        if op == "status":
            return info
        if op == "stop":
            return self.rt.illustrations.stop(token, self.space)
        if op == "review" and body.get("confirmed") is True:
            with self.db.transaction():
                self._check(body)
                return self.rt.illustrations.review_again(
                    token, self.space, identifier(body.get("request"))
                )
        raise ValueError("请检查图片操作并确认是否使用 Codex")
