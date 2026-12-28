"""方案素材与公开图库隔离，保留校正方向、去掉元数据后的图片。"""

import hashlib
import secrets
import time
from io import BytesIO

from catalog import image_files, strings
from PIL import Image

SCHEMA = """
CREATE TABLE IF NOT EXISTS materials(
 id TEXT PRIMARY KEY, space TEXT NOT NULL, digest TEXT NOT NULL,
 width INTEGER NOT NULL, height INTEGER NOT NULL, created INTEGER NOT NULL,
 content BLOB NOT NULL, thumb BLOB NOT NULL, UNIQUE(space,digest)
);
"""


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


def validate(db, space, ids):
    keys = strings(ids, 3)
    if any(not db.first("SELECT 1 FROM materials WHERE space=? AND id=?", (space, key)) for key in keys):
        raise KeyError("素材不在当前浏览器的空间内")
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
