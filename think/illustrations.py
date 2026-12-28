"""第二阶段只执行用户确认过的生图请求，保存原图与预览即结束。"""

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import handoff
import image_api
import materials
import recording
from catalog import image_files
from storage import Busy, pack

LOG = logging.getLogger("image-collection")
TABLE = """
CREATE TABLE IF NOT EXISTS illustrations(
 token TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id), revision INTEGER NOT NULL,
 source TEXT NOT NULL, number INTEGER NOT NULL, parent TEXT NOT NULL, spec TEXT NOT NULL,
 state TEXT NOT NULL, phase TEXT NOT NULL, owner TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
 created INTEGER NOT NULL, updated INTEGER NOT NULL, width INTEGER, height INTEGER,
 content BLOB, thumb BLOB
);
CREATE INDEX IF NOT EXISTS artwork_by_project ON illustrations(project,created DESC);
CREATE UNIQUE INDEX IF NOT EXISTS painting ON illustrations(project)
    WHERE state IN ('queued','running','stopping');
"""
META = """a.token,a.project,a.revision,a.source,a.number,a.parent,a.state,a.phase,a.error,a.created,
          a.updated,a.width,a.height,json_extract(a.spec,'$.prepared.digest') AS digest,json_extract(a.spec,'$.note') AS note,
          COALESCE(json_extract(a.spec,'$.prepared.ratio'),json_extract(a.spec,'$.ratio')) AS ratio, a.content IS NOT NULL AS ready,
          CASE WHEN a.source='' THEN a.spec END AS manuscript"""
RUNNING = "state IN ('queued','running','stopping')"


class Stopped(Exception):
    pass


def public(row):
    data = dict(row)
    # 只在手稿成图中需要原始画面。来自岗位的图片已有不可变的对应任务。
    if raw := data.pop("manuscript"):
        spec = json.loads(raw)
        data["manual"] = {
            **spec.get("manual", {"topic": "原始制图说明", "picture": spec["instructions"], "line": ""}),
            "products": spec["products"],
            "ratio": spec["ratio"],
        }
    data["ready"] = bool(data["ready"])
    return data


class Illustrations:
    def __init__(self, db, owner, process):
        self.db = db
        self.owner = owner
        self.process = process
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="97api-image")
        with db.mutex:
            db.conn.executescript(TABLE)
        self.recover()

    def close(self):
        self.pool.shutdown(wait=True)

    def active(self, project=None):
        where = " AND project=?" if project else ""
        return self.db.rows(
            "SELECT token,owner FROM illustrations WHERE " + RUNNING + where,
            (project,) if project else (),
        )

    def recover(self):
        with self.db.transaction():
            for row in self.active():
                if row["owner"] != self.process(row["owner"].split("/")[0]):
                    self._failed(
                        row["token"], "此前生图中断，已提交的请求可能计费。请核对后再决定是否重新生图。"
                    )
        return len(self.active())

    def list(self, project, space):
        rows = self.db.rows(
            f"""SELECT {META} FROM illustrations a JOIN project_spaces p ON p.id=a.project
                                 WHERE a.project=? AND p.space=? ORDER BY a.created DESC,a.rowid DESC""",
            (project, space),
        )
        return [public(row) for row in rows]

    def _find(self, token, space, fields):
        row = self.db.first(
            f"""SELECT {fields} FROM illustrations a JOIN project_spaces p ON a.project=p.id
                             WHERE a.token=? AND p.space=?""",
            (token, space),
        )
        if not row:
            raise KeyError("没有找到这张成图")
        return row

    def status(self, token, space):
        return public(self._find(token, space, META))

    def file(self, token, space, small):
        col = "a.thumb" if small else "a.content"
        row = self._find(token, space, col)
        if not row[0]:
            raise KeyError("图片暂未就绪")
        return row[0]

    def _capacity(self, space):
        if self.db.first(
            f"""SELECT 1 FROM illustrations a JOIN project_spaces p ON p.id=a.project
                             WHERE p.space=? AND a.{RUNNING}""",
            (space,),
        ):
            raise Busy("上一次生图仍在进行，请等待或先停止")
        if len(self.active()) >= 4:
            raise Busy("当前等待生图的任务较多，请稍后再试")
        image_api.config()

    def require_parent(self, parent, space, key, source, number, spec, *, retry_parent=None):
        original = self.status(parent, space)
        valid = original["ready"]
        if retry_parent is not None:
            valid = original["state"] in ("failed", "stopped") and original["parent"] == retry_parent
        if (
            not valid
            or original["project"] != key
            or original["source"] != source
            or original["number"] != number
        ):
            raise ValueError("请选择本稿生成的图片进行修改或重试")
        prior = json.loads(self._find(parent, space, "a.spec")[0])
        # 选图和编辑可能在不同窗口同时发生，不能将新产品套到旧手稿上。
        if any(prior[k] != spec[k] for k in ("products", "ratio", "instructions")):
            raise Busy("素材或制图说明已经变化，请先按当前方案重新生图")
        return prior

    def start(self, record, space, token, source, number, spec, *, parent="", previous=None, guides=()):
        key = record["id"]
        with self.db.transaction():
            old = self.db.first(
                "SELECT project,spec,number,source,parent FROM illustrations WHERE token=?", (token,)
            )
            if old:
                if (
                    old["project"] != key
                    or old["spec"] != pack(spec)
                    or old["number"] != number
                    or old["source"] != source
                    or old["parent"] != parent
                ):
                    raise Busy("此生图编号已用，请刷新查看最新进度")
                return self.status(token, space)
            last = self.db.first(
                "SELECT token FROM illustrations WHERE project=? ORDER BY rowid DESC LIMIT 1", (key,)
            )
            if (last[0] if last else None) != previous:
                raise Busy("方案已经有新的图片记录，请先刷新查看")
            if parent:
                self.require_parent(parent, space, key, source, number, spec)
            self._capacity(space)
            now = int(time.time())
            self.db.rows(
                """INSERT INTO illustrations
                  (token,project,revision,source,number,parent,spec,state,phase,owner,created,updated)
                  VALUES (?,?,?,?,?,?,?,'queued','queued',?,?,?)""",
                (
                    token,
                    key,
                    record["revision"],
                    source,
                    number,
                    parent,
                    pack(spec),
                    self.owner,
                    now,
                    now,
                ),
            )
            for position, data in enumerate(guides, 1):
                self.db.rows("INSERT INTO art_guides VALUES(?,?,?)", (token, position, data))
            self.db.mark_task(key, token, painting=True)
        self.pool.submit(self._execute, token, space)
        return self.status(token, space)

    def stop(self, token, space):
        with self.db.transaction():
            current = self.status(token, space)
            if current["state"] == "queued":
                self._failed(token, "", "stopped")
            elif current["state"] == "running":
                self._set(token, "stopping")
            return self.status(token, space)

    def _set(self, token, state, error="", phase=None):
        self.db.rows(
            "UPDATE illustrations SET state=?,phase=?,error=?,updated=? WHERE token=?",
            (state, phase or state, error, int(time.time()), token),
        )

    def _failed(self, token, message, state="failed"):
        if self.db.first("SELECT content IS NOT NULL FROM illustrations WHERE token=?", (token,))[0]:
            self._set(token, "done")
        else:
            self._set(token, state, message)

    def view(self, token, space, position=0):
        """原样取回送到岗位的 WebP。0 为该版成图，1、2 为两张可选的图库参考。"""
        if position:
            self._find(token, space, "a.project")
            row = self.db.first(
                "SELECT content FROM art_guides WHERE token=? AND position=?", (token, position)
            )
            if not row:
                raise KeyError("本次没有这张图库参考")
            return row[0]
        saved = self._find(token, space, "(SELECT content FROM rendered_views WHERE token=a.token)")[0]
        if saved:
            return saved
        return image_files(self.file(token, space, False), limit=image_api.MAX_IMAGE)[0]

    def inputs(self, token, space, spec, parent):
        photos = [materials.image(self.db, space, k) for k in spec["products"]]
        packet = spec.get("prepared")
        if packet:
            photos.extend(self.view(token, space, i + 1) for i in range(len(spec.get("guides", []))))
            if parent:
                photos.append(self.view(parent, space))
            handoff.ensure(packet, photos)
        return photos

    def _render(self, token, space, spec, number, photos, check, event):
        task = {"id": "paint", "stage": "生图", "path": number}
        packet = spec["prepared"]
        with recording.Dispatch(
            self.db, "art", token, task, "paint", "按需生图 · 97API", packet
        ) as dispatch:
            dispatch.update("started", image_api.MODEL)
            raw = image_api.draw(packet, photos, check=check, event=event)
            check()
            try:
                view, thumb = image_files(raw, limit=image_api.MAX_IMAGE)
                meta = recording.describe(raw)
            except (ValueError, OSError):
                raise image_api.ImageError("output") from None
            with self.db.transaction():
                check()
                self.db.rows(
                    "UPDATE illustrations SET content=?,thumb=?,width=?,height=? WHERE token=?",
                    (raw, thumb, meta["width"], meta["height"], token),
                )
                self.db.rows("INSERT INTO rendered_views VALUES(?,?)", (token, view))
                dispatch.finish({"kind": "image", "key": token, **meta})
                self._set(token, "done")

    def _execute(self, token, space):
        submitted = False

        def check():
            if self.db.first("SELECT state FROM illustrations WHERE token=?", (token,))[0] == "stopping":
                raise Stopped()

        def event(phase):
            nonlocal submitted
            with self.db.transaction():
                check()
                self._set(token, "running", phase=phase)
                submitted = True

        try:
            with self.db.transaction():
                row = self._find(token, space, "a.state,a.spec,a.parent,a.number")
                if row["state"] != "queued":
                    return
                self._set(token, "running", phase="preparing")
            spec = json.loads(row["spec"])
            photos = self.inputs(token, space, spec, row["parent"])
            check()
            self._render(token, space, spec, row["number"], photos, check, event)
        except Stopped:
            message = (
                "已停止本站等待。97API 已接收的请求仍可能计费，请核对后再决定是否重新生图。"
                if submitted
                else ""
            )
            self._failed(token, message, "stopped")
        except image_api.ImageError as exc:
            self._failed(token, str(exc))
        except Exception as exc:
            LOG.error("生图中断 %s", type(exc).__name__)
            self._failed(token, "生图没有完成。方案和素材已保留，请稍后再试。")
