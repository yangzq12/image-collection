"""只归档应用发出的岗位请求和对应交付。与用于恢复工作的 role_calls 分开，保留每次修正。"""

import hashlib
import json
import re
import time
from io import BytesIO

import codex_client
import image_api
from PIL import Image
from storage import pack

SCHEMA = """
CREATE TABLE IF NOT EXISTS dispatches(
 seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, owner TEXT NOT NULL, task TEXT NOT NULL,
 stage TEXT NOT NULL, pass INTEGER NOT NULL, path INTEGER NOT NULL, role TEXT NOT NULL,
 title TEXT NOT NULL, attempt INTEGER NOT NULL, repair INTEGER NOT NULL,
 started INTEGER NOT NULL, finished INTEGER, state TEXT NOT NULL,
 model TEXT, tools TEXT, packet TEXT NOT NULL, reply TEXT,
 UNIQUE(scope,owner,stage,pass,task,attempt)
);
CREATE INDEX IF NOT EXISTS dispatch_owner ON dispatches(scope,owner,seq);
CREATE TABLE IF NOT EXISTS art_guides(
 token TEXT NOT NULL REFERENCES illustrations(token), position INTEGER NOT NULL, content BLOB NOT NULL,
 PRIMARY KEY(token,position)
);
CREATE TABLE IF NOT EXISTS rendered_views(
 token TEXT PRIMARY KEY REFERENCES illustrations(token), content BLOB NOT NULL
);
"""
APP_VERSION = 1
IMAGE_EXTENSIONS = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}


def image_type(content):
    with Image.open(BytesIO(content), formats=["PNG", "JPEG", "WEBP"]) as im:
        return Image.MIME[im.format]


FIELDS = "task,stage,pass,path,role,title,attempt,repair,started,finished,state,model,tools,packet,reply"


def now():
    return time.time_ns() // 1_000_000


def digest(content):
    return hashlib.sha256(content).hexdigest()


def fingerprint(request, files):
    """身份只取实际发送的参数和顺序一致的图片字节。目录、临时会话号和本机图片键不进入摘要。"""
    value = [request, [f["sha256"] for f in files]]
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def describe(content):
    with Image.open(BytesIO(content)) as im:
        return {
            "sha256": digest(content),
            "bytes": len(content),
            "mimeType": Image.MIME[im.format],
            "width": im.width,
            "height": im.height,
        }


def products(keys, uses=()):
    """images 是引用清单，files 是实际送进客户端的字节，二者始终一一对应。"""
    return [
        {
            "kind": "product",
            "key": key,
            "label": "主体参考" if i == 0 else "补充参考",
            "use": uses[i] if i < len(uses) else ("主体身份与外观" if not i else "补充细节与其他角度"),
        }
        for i, key in enumerate(keys)
    ]


def artwork(token):
    return {
        "kind": "parent",
        "key": token,
        "label": "修改底图",
        "use": "保持未要求调整的部分",
    }


def packet(title, rules, text, schema, refs, photos, *, methods=(), mapping=None):
    """应用层可复核的原生字段。path 对应压缩包中的文件名。"""
    native = codex_client.request_fields(title, rules, text, schema, len(photos))
    files = [
        {"index": i, "file": item["path"], **ref, **describe(photo)}
        for i, (ref, photo, item) in enumerate(
            zip(refs, photos, native["turn/start"]["input"][1:], strict=True), 1
        )
    ]
    return {
        "version": APP_VERSION,
        "kind": "codex",
        "policy": codex_client.policy(),
        "request": native,
        "images": files,
        "digest": fingerprint(native, files),
        "methods": list(methods),
        "mapping": mapping or {},
    }


class Dispatch:
    """任务的每一次实际派发一条。命中上一轮已交付的缓存时不新建记录。"""

    def __init__(self, db, scope, owner, task, role, title, request, *, cycle=1):
        self.db = db
        # 固定在记录写入时，避免稍后在原对象上修改 schema 或图序时误以为与归档一致。
        raw = pack(request)
        self.request = json.loads(raw)
        self.closed = False
        key = (scope, owner, task["stage"], cycle, task["id"])
        with db.transaction():
            n = db.first(
                """SELECT COALESCE(MAX(attempt),0)+1 FROM dispatches
                   WHERE scope=? AND owner=? AND stage=? AND pass=? AND task=?""",
                key,
            )[0]
            self.seq = db.first(
                """INSERT INTO dispatches
                (scope,owner,stage,pass,task,attempt,path,role,title,repair,started,state,packet)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,'running',?) RETURNING seq""",
                (
                    *key,
                    n,
                    task.get("path", 0),
                    role,
                    title,
                    int(bool(task.get("repair_of"))),
                    now(),
                    raw,
                ),
            )[0]

    def update(self, event, value):
        if event == "thread":
            if self.request["request"]["thread/start"] != value:
                raise codex_client.ProviderError(codex_client.MISMATCH)
        elif event == "prepared":
            thread, turn, photos = value
            if self.request["request"] != {"thread/start": thread, "turn/start": turn} or [
                digest(p) for p in photos
            ] != [r["sha256"] for r in self.request["images"]]:
                raise codex_client.ProviderError(codex_client.MISMATCH)
        elif event == "started":
            model = (
                value
                if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", value)
                else "Codex"
            )
            self.db.rows("UPDATE dispatches SET model=? WHERE seq=?", (model, self.seq))

    def __enter__(self):
        self.observer = None
        if self.request.get("kind") == "codex":
            self.observer = codex_client.observe(self.update)
            self.observer.__enter__()
        return self

    def finish(self, reply, state="done", *, adjusted=None):
        if adjusted:
            self.db.rows(
                "UPDATE dispatches SET packet=json_set(packet,'$.adjusted',json(?)) WHERE seq=?",
                (pack(adjusted), self.seq),
            )
        self.db.rows(
            "UPDATE dispatches SET state=?,finished=?,reply=? WHERE seq=?",
            (state, now(), pack(reply) if reply is not None else None, self.seq),
        )
        self.closed = True

    def __exit__(self, *exc):
        if self.observer:
            self.observer.__exit__(*exc)
        if not self.closed:
            with self.db.transaction():
                message = (
                    str(exc[1])
                    if isinstance(exc[1], image_api.ImageError)
                    else codex_client.issue(exc[1])
                )
                if message:
                    self.db.rows(
                        "UPDATE dispatches SET packet=json_set(packet,'$.issue',?) WHERE seq=?",
                        (message, self.seq),
                    )
                self.finish(None, "interrupted")


def records(db, scope, owner, *, active=False):
    """调用方必须先核验项目、写作或成图任务的归属。永不接受客户端提交的数据库行号。"""
    rows = db.rows(
        f"SELECT {FIELDS} FROM dispatches WHERE scope=? AND owner=? ORDER BY seq", (scope, owner)
    )
    result = []
    for row in rows:
        item = dict(row)
        item.update(json.loads(item.pop("packet")))
        item["repair"] = bool(item["repair"])
        item["tools"] = json.loads(item["tools"] or "[]")
        item["response"] = json.loads(item.pop("reply") or "null")
        if item["state"] == "running" and (
            not active
            or any(
                other["task"] == item["task"]
                and other["pass"] == item["pass"]
                and other["stage"] == item["stage"]
                and other["attempt"] > item["attempt"]
                for other in rows
            )
        ):
            item["state"] = "interrupted"
        result.append(item)
    return result
