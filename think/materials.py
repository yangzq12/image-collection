"""方案素材与公开图库隔离，保留校正方向、去掉元数据后的图片。"""

import hashlib
import secrets
import time
from io import BytesIO

from catalog import image_files, integer, strings
from PIL import Image
from storage import Busy

SCHEMA = """
CREATE TABLE IF NOT EXISTS materials(
 id TEXT PRIMARY KEY, space TEXT NOT NULL, digest TEXT NOT NULL,
 width INTEGER NOT NULL, height INTEGER NOT NULL, created INTEGER NOT NULL,
 content BLOB NOT NULL, thumb BLOB NOT NULL, UNIQUE(space,digest)
);
CREATE INDEX IF NOT EXISTS recent_materials ON materials(space,created DESC);
"""

# 所有引用都在方案空间内。更换方案素材后，旧的岗位记录和手稿成图仍能找到当时的照片。
USED = """
WITH used(id) AS (
    SELECT m.value FROM project_spaces s JOIN projects p USING(id)
    JOIN json_each(p.body, '$.products') m WHERE s.space=:space
    UNION
    SELECT m.value FROM project_spaces s JOIN project_runs r ON s.id=r.project
    JOIN json_each(r.original, '$.products') m WHERE s.space=:space
    UNION
    SELECT m.value FROM project_spaces s JOIN illustrations a ON s.id=a.project
    JOIN json_each(a.spec, '$.products') m WHERE s.space=:space
)
"""
PAGE_SIZE = 24


def available(db, space):
    return bool(db.first("SELECT 1 FROM materials WHERE space=? LIMIT 1", (space,)))


def recent(db, space, offset):
    offset = integer(offset, 0, 1_000_000)
    rows = db.rows(
        USED
        + """
        SELECT id,width,height,created,id IN (SELECT id FROM used) AS used
        FROM materials WHERE space=:space ORDER BY created DESC,rowid DESC LIMIT :n OFFSET :offset""",
        {"space": space, "n": PAGE_SIZE + 1, "offset": offset},
    )
    return {
        "pictures": [{**dict(row), "used": bool(row["used"])} for row in rows[:PAGE_SIZE]],
        "more": len(rows) > PAGE_SIZE,
    }


def discard(db, space, key):
    """删除前在事务内复查，避免旧窗口删除另一个窗口刚刚保存的素材。"""
    with db.transaction():
        row = db.first(
            USED
            + """SELECT id IN (SELECT id FROM used) FROM materials
                WHERE space=:space AND id=:id""",
            {"space": space, "id": key},
        )
        if not row:
            raise KeyError("没有这张素材")
        if row[0]:
            raise Busy("这张照片仍用于方案或创作记录，需要保留")
        db.rows("DELETE FROM materials WHERE space=? AND id=?", (space, key))
        return {"removed": True, "more": available(db, space)}


def upload(db, space, raw):
    full, thumb = image_files(raw)
    digest = hashlib.sha256(full).hexdigest()
    with Image.open(BytesIO(full)) as picture:
        width, height = picture.size
    with db.transaction():
        db.rows(
            "INSERT OR IGNORE INTO materials VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), space, digest, width, height, int(time.time()), full, thumb),
        )
        return dict(
            db.first("SELECT id,width,height FROM materials WHERE space=? AND digest=?", (space, digest))
        )


class UnavailablePhoto(KeyError):
    """访问空间已变化或未使用的素材已被删除。"""


def validate(db, space, ids):
    keys = strings(ids, 3)
    if any(not db.first("SELECT 1 FROM materials WHERE space=? AND id=?", (space, key)) for key in keys):
        raise UnavailablePhoto("素材不在当前浏览器的空间内")
    return keys


def image(db, space, key, *, small=False):
    field = "thumb" if small else "content"
    row = db.first(f"SELECT {field} FROM materials WHERE id=? AND space=?", (key, space))
    if not row:
        raise KeyError("没有这张素材")
    return row[0]


def for_job(db, sid, keys):
    """读取经过保存时校验的本次快照。仍须核对任务的实际所有者。"""
    if not keys:
        return []
    who = db.first(
        """SELECT s.space FROM jobs j JOIN project_runs r USING(token)
                      JOIN project_spaces s ON r.project=s.id WHERE j.sid=?""",
        (sid,),
    )
    if not who:
        raise KeyError("任务无所属方案")
    return [image(db, who["space"], k) for k in keys]
