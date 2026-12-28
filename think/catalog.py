"""一个可检索的图库。公开文字索引和本机补充记录分开保存。"""

import json
import os
import re
import secrets
import tempfile
import threading
import time
from collections import defaultdict
from hashlib import sha256
from io import BytesIO

from net import DATA, ROOT
from picture_search import match_methods, rank, split_query
from PIL import Image, ImageOps, UnidentifiedImageError
from review import action
from search_text import TextIndex, normalize
from storage import Busy, pack

WAYS = ("巧思", "讲解", "展示", "感染", "证明", "素材")
SOURCES = {
    "pitt": "Pitt",
    "jd": "京东",
    "cgl": "CGL",
    "pku": "PKU",
    "pexels-ads": "Pexels Ads",
    "chasm": "CHASM",
    "pexels": "Pexels",
    "upload": "本地上传",
}
MAX_FILE = 16 * 1024 * 1024
MAX_PIXELS = 32_000_000
DECODERS = threading.BoundedSemaphore(2)
MEDIA = re.compile(r"[a-z][a-z-]{0,19}/[a-f0-9]{8,64}")
ASSETS = """
CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, updated INTEGER NOT NULL,
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contributors (
    item TEXT PRIMARY KEY, space TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    id TEXT NOT NULL, space TEXT NOT NULL, revision INTEGER NOT NULL,
    updated INTEGER NOT NULL, content TEXT, PRIMARY KEY (id,space)
);
CREATE INDEX IF NOT EXISTS observation_space ON observations(space) WHERE content IS NOT NULL;
CREATE INDEX IF NOT EXISTS contributor_space ON contributors(space);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY, created INTEGER NOT NULL
);
"""


def clean(text, limit=800, *, required=False):
    if (
        not isinstance(text, str)
        or len(text) > limit
        or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", text)
    ):
        raise ValueError(f"请输入 {limit} 字以内的有效文字")
    text = text.strip()
    if required and not text:
        raise ValueError("请填写必填内容")
    return text


def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"请输入 {lo} 至 {hi} 之间的整数")
    return value


def strings(value, limit):
    if (
        not isinstance(value, list)
        or len(value) > limit
        or any(not isinstance(v, str) or len(v) > 96 for v in value)
    ):
        raise ValueError("所选条目无效或过多")
    return list(dict.fromkeys(value))


def load(path, default=None):
    if not path.exists() and default is not None:
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def taxonomy():
    tax = load(ROOT / "taxonomy.json")
    axes = {
        v["id"]: {k: name for g in v["groups"] for k, name in g["items"].items()} for v in tax["axes"]
    }
    axes.update({k: v["items"] for k, v in tax["visual"]["parts"].items()})
    return axes


def image_files(raw):
    """解码后重新保存，去掉 EXIF、定位及附带数据。保留透明通道。"""
    if not raw or len(raw) > MAX_FILE:
        raise ValueError("请选择不超过 16 MB 的图片")
    try:
        with DECODERS, Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > MAX_PIXELS or getattr(im, "is_animated", False):
                raise ValueError("请使用不超过 3200 万像素的静态图片")
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
            im.info.clear()
            full, thumb = BytesIO(), BytesIO()
            im.save(full, "WEBP", quality=94, method=4)
            im.thumbnail((640, 640), Image.Resampling.LANCZOS)
            im.save(thumb, "WEBP", quality=86)
            return full.getvalue(), thumb.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, OverflowError):
        raise ValueError("图片无法读取，请选择有效的 JPG、PNG 或 WebP 文件") from None


class Catalog:
    def __init__(self, runtime, root=ROOT, uploads=None):
        self.rt = runtime
        self.db = runtime.store
        self.root = root
        self.upload_dir = uploads or root / "data/collection"
        self.lock = threading.RLock()
        with self.db.mutex:
            self.db.conn.executescript(ASSETS)
        self.net = runtime.flow.net
        self.featured = load(DATA / "featured.json")
        self.base = load(DATA.parent / "observe/library.json")
        self.prompt_path = root / "data/observe/restore-prompts.json"
        self._prompts = None
        self.references = load(DATA / "references.json")
        self.methods = self.net.items
        self.names = {k: m["name"] for k, m in self.methods.items()}
        self.files = {}
        self.rows = {}
        self.notes = {}
        self.observations = {}
        self.cases = defaultdict(list)
        for key, ids in self.references.items():
            if key not in self.base or not set(ids) <= self.methods.keys():
                raise ValueError("案例引用不完整")
            for method in ids:
                self.cases[method].append(key)
        if not self.featured.keys() <= self.base.keys():
            raise ValueError("精选案例缺少来源")
        for key, obs in self.base.items():
            self._add(
                key,
                key.split("/")[0],
                obs["way"],
                self.featured.get(key, obs["core"].rstrip("。")),
                self.references.get(key, []),
            )
        axes = taxonomy()
        marks = load(root / "data/marks.json", {})
        for raw in load(root / "data/pictures.json", []):
            key = "asset/" + raw["id"]
            tags = [axes.get(a, {}).get(v, "") for a, v in raw.get("tags", {}).items()]
            self.base[key] = {
                "core": raw["title"] or raw["note"],
                "idea": raw["note"],
                "purpose": "",
                "tags": list(filter(None, tags)),
                "keys": [],
                "mark": marks.get(raw["id"]),
            }
            self._add(key, raw["source"], "素材", raw["title"] or raw["note"], [])
        self.examples = {}
        for method in self.methods.values():
            for example in method["examples"]:
                if example.get("subject"):
                    self.examples.setdefault(example["pic"], example["subject"])
        self.feature_order = list(self.featured)
        self.priority = {k: i for i, k in enumerate(self.feature_order)}
        self.docs = {k: normalize(self._text(k)) for k in self.base}
        self.index = TextIndex(self.docs)
        self.primary = {key: self._primary(key) for key in self.base}

        self.generation = None
        self.refresh()

    def _files(self, key):
        if not MEDIA.fullmatch(key):
            raise ValueError("不支持的图片编号")
        source, code = key.split("/")
        if source == "upload":
            return self.upload_dir / (code + ".small.webp"), self.upload_dir / (code + ".webp")
        if source == "asset":
            return self.root / "thumbs" / (code + ".jpg"), self.root / "images" / (code + ".jpg")
        return self.root / "data/observe/thumbs" / (key + ".jpg"), self.root / "library" / source / code[
            :2
        ] / (code + ".jpg")

    def _add(self, key, source, way, title, methods):
        thumb, full = self._files(key)
        self.files[key] = (thumb, full)
        width, height = 0, 0
        try:
            with Image.open(thumb if thumb.is_file() else full) as image:
                width, height = image.size
        except (OSError, Image.DecompressionBombError):
            pass
        self.rows[key] = {
            "id": key,
            "source": source,
            "way": way,
            "title": title,
            "width": width,
            "height": height,
            "methods": methods,
            "hasImage": bool(width and height),
        }

    def _primary(self, key):
        return normalize(
            " ".join(
                (
                    self.rows[key]["title"],
                    self.base.get(key, {}).get("core", ""),
                    self.notes.get(key, {}).get("tags", ""),
                    *(v["tags"] for v in self.observations.get(key, {}).values()),
                )
            )
        )

    def _text(self, key):
        r = self.base.get(key, {})
        card = self.rows[key]
        note = self.notes.get(key, {})
        return " ".join(
            [
                card["title"],
                card["way"],
                SOURCES.get(card["source"], card["source"]),
                r.get("core", ""),
                r.get("purpose") or "",
                r.get("idea") or "",
                *r.get("also", []),
                *r.get("tags", []),
                *(v["see"] + " " + v["why"] for v in r.get("keys", [])),
                note.get("insight", ""),
                note.get("tags", ""),
                *(v["insight"] + " " + v["tags"] for v in self.observations.get(key, {}).values()),
                *(self.names[m] for m in card["methods"]),
            ]
        )

    def refresh(self):
        # 网站与智能体都能读到刚提交的笔记和方法，共用同一套索引。
        with self.lock, self.db.mutex:
            self.net.refresh()
            stamp = (
                *self.db.first("SELECT count(*),sum(revision) FROM notes"),
                *self.db.first("SELECT count(*),sum(revision) FROM observations"),
                self.net.learned,
            )
            if stamp == self.generation:
                return
            self.methods = self.net.items
            self.names = {k: m["name"] for k, m in self.methods.items()}
            self.method_docs = {
                k: normalize(
                    " ".join(
                        [
                            k,
                            m["name"],
                            m["why"],
                            m["how"],
                            m["check"],
                            m["when"],
                            self.net.posts[m["post"]]["name"],
                            *self.net.conditions.index.get(k, ()),
                        ]
                    )
                )
                for k, m in self.methods.items()
            }
            rows = self.db.rows("SELECT * FROM notes ORDER BY updated DESC,rowid DESC")
            self.notes = {}
            self.local_cases = defaultdict(list)
            for record in rows:
                key = record["id"]
                note = {
                    **json.loads(record["content"]),
                    "revision": record["revision"],
                    "updated": record["updated"],
                }
                self.notes[key] = note
                if key.startswith("upload/") and key not in self.rows:
                    self._add(key, "upload", note["way"], note["title"], [])
                if key in self.rows:
                    for mid in note["methods"]:
                        self.local_cases[mid].append(key)
            previous = set(self.observations)
            self.observations = defaultdict(dict)
            for record in self.db.rows(
                "SELECT * FROM observations WHERE content IS NOT NULL ORDER BY updated DESC"
            ):
                key = record["id"]
                note = {
                    **json.loads(record["content"]),
                    "revision": record["revision"],
                    "updated": record["updated"],
                }
                self.observations[key][record["space"]] = note
                if key in self.rows:
                    for mid in note["methods"]:
                        self.local_cases[mid].append(key)
            evidence = defaultdict(list)
            for mid, method in self.methods.items():
                if method.get("local"):
                    for example in method["examples"]:
                        evidence[example["pic"]].append(mid)
            changed = (self.notes.keys() | evidence.keys() | self.observations.keys()) & self.rows.keys()
            for key in changed | previous.intersection(self.rows):
                note = self.notes.get(key, {})
                original = self.rows[key]
                linked = [mid for v in self.observations.get(key, {}).values() for mid in v["methods"]]
                methods = list(
                    dict.fromkeys(
                        self.references.get(key, []) + evidence[key] + note.get("methods", []) + linked
                    )
                )
                self.rows[key] = {
                    **original,
                    "way": note.get("way", original["way"]),
                    "title": note.get("title", original["title"]),
                    "methods": methods,
                }
            self.primary.update(
                {key: self._primary(key) for key in changed | previous.intersection(self.rows)}
            )
            self.note_docs = {k: normalize(self._text(k)) for k in changed}
            self.note_index = TextIndex(self.note_docs)
            self.generation = stamp

    def _item(self, key):
        if not isinstance(key, str) or key not in self.rows:
            raise KeyError("未找到对应的图片")
        return self.rows[key]

    def file(self, key, small):
        if key not in self.files:
            self.refresh()
        self._item(key)
        thumb, full = self.files[key]
        file = thumb if (small or not full.is_file()) and thumb.is_file() else full
        if not file.is_file():
            raise KeyError("本机未安装这张图片")
        return file

    def _method(self, key):
        if not isinstance(key, str) or key not in self.methods:
            raise KeyError("未找到对应的方法")
        m = self.methods[key]
        post = self.net.posts[m["post"]]
        return {
            "id": key,
            "name": m["name"],
            "layer": post["layer"],
            "post": post["name"],
            "why": m["why"],
            "status": self.net.status(key),
            "local": m.get("local", False),
        }

    def _contributed(self, space):
        """只用于当前浏览器筛选。结果集按图片或方法编号取交集，不返回浏览器标识。"""
        return {
            r[0]
            for r in self.db.rows(
                """SELECT item FROM contributors WHERE space=?
            UNION SELECT id FROM observations WHERE space=? AND content IS NOT NULL""",
                (space, space),
            )
        }

    def summary(self, space=None):
        self.refresh()
        with self.lock, self.db.mutex:
            own = self._contributed(space) if space else set()
            return {
                "mine": {
                    "pictures": len(own & self.rows.keys()),
                    "methods": len(own & self.methods.keys()),
                },
                "pictures": len(self.rows),
                "methods": [self._method(k) for k in self.methods],
                "posts": [
                    {k: v[k] for k in ("id", "name", "layer", "job", "owns")}
                    for v in self.net.posts.values()
                ],
                "ways": list(WAYS),
                "sources": {
                    k: SOURCES.get(k, k) for k in sorted({v["source"] for v in self.rows.values()})
                },
                "photos": sum(r["hasImage"] for r in self.rows.values()),
                "uploads": sum(1 for k in self.rows if k.startswith("upload/")),
            }

    def _related(self, key):
        m = self.methods[key]
        ids = (
            [r["pic"] for r in m["examples"]]
            + list(self.local_cases[key])
            + [r["pic"] for r in m["additional"]]
            + self.cases[key]
        )
        return [k for k in dict.fromkeys(ids) if k in self.rows]

    def _mine(self, key, space):
        row = self.db.first("SELECT space FROM contributors WHERE item=?", (key,))
        return space == (row["space"] if row else "local")

    def method(self, key, space=None):
        self.refresh()
        with self.lock, self.db.mutex:
            short = self._method(key)
            m = self.methods[key]
            linked = self._related(key)
            return {
                **short,
                **{k: m[k] for k in ("check", "how", "when", "not_when", "examples")},
                "cases": [self.rows[p] for p in linked[:8]],
                "count": len(linked),
                "terms": self.net.conditions.index.get(key, ()),
                "canManage": bool(m.get("local") and self._mine(key, space)),
            }

    def _evidence(self, key, photo):
        method = self.methods[key]
        example = next((v for v in method["examples"] if v["pic"] == photo), {})
        return {**self._method(key), "evidence": example.get("see", "")}

    def _similar(self, key):
        item = self.rows[key]
        topic = self.base.get(key, {}).get("core") or item["title"]
        scores = self.index.scores(topic)
        for k in self.note_docs:
            scores.pop(k, None)
        scores.update(self.note_index.scores(topic))
        candidates = set()
        for mid in item["methods"]:
            candidates.update(self._related(mid))
        candidates.update(p for p, _ in scores.most_common(28))
        methods = set(item["methods"])

        def rank(pid):
            common = methods.intersection(self.rows[pid]["methods"])
            value = scores[pid]
            return (
                -(value / (24 + value) + 0.32 * min(2, len(common))),
                self.priority.get(pid, 10000),
                pid,
            )

        seen = {item["title"]}
        related = []
        for pid in sorted(candidates - {key}, key=rank):
            row = self.rows[pid]
            if row["title"] not in seen:
                related.append(row)
                seen.add(row["title"])
            if len(related) == 5:
                break
        return related

    def detail(self, key, space=None):
        self.refresh()
        with self.lock, self.db.mutex:
            item = self._item(key)
            record = self.base.get(key, {})
            note = self.notes.get(key)
            return {
                **item,
                "record": record,
                "note": note,
                "subject": self.examples.get(key, ""),
                "canEdit": bool(note and self._mine(key, space)),
                "observations": [
                    {**entry, "mine": author == space}
                    for author, entry in self.observations.get(key, {}).items()
                ],
                "methods": [self._evidence(k, key) for k in item["methods"]],
                "similar": self._similar(key),
            }

    def prompt(self, key):
        """只在站内按需查看。本机资料不进入公开索引、模型上下文或 MCP。"""
        self._item(key)
        with self.lock:
            if self._prompts is None:
                self._prompts = load(self.prompt_path, {})
            if not self._prompts.get(key):
                raise KeyError("本机没有这张图片的还原词")
            return {"prompt": self._prompts[key]}

    def _upload(self, key, blobs, created):
        self.upload_dir.mkdir(exist_ok=True, parents=True, mode=0o700)
        for file, blob in zip(self._files(key), reversed(blobs), strict=True):
            if file.is_file() and not file.is_symlink() and file.read_bytes() == blob:
                continue
            with tempfile.NamedTemporaryFile(
                dir=self.upload_dir, suffix=".part", delete=False
            ) as handle:
                part = handle.name
                try:
                    handle.write(blob)
                    handle.flush()
                    os.fsync(handle.fileno())
                    os.link(part, file)
                    created.append(file)
                except FileExistsError:
                    raise Busy("本机已有同名文件，请先核对备份") from None
                finally:
                    os.unlink(part)

    def _annotation(self, body):
        methods = strings(body.get("methods", []), 3)
        if not set(methods) <= self.methods.keys():
            raise ValueError("请检查关联方法")
        return {
            "tags": clean(body.get("tags", ""), 200),
            "insight": clean(body.get("insight", ""), 1500),
            "methods": methods,
        }

    def observe(self, body, *, space):
        """不同浏览器独立补充观察。只读标记会显示在界面，浏览器标识不出现在返回值中。"""
        self.refresh()
        key = self._item(body.get("id"))["id"]
        revision = integer(body.get("revision", 0), 0, 2**31)
        data = self._annotation(body)
        remove = body.get("remove") is True
        if not remove and not data["insight"]:
            raise ValueError("请写下在图片上观察到的细节")
        with self.lock, self.db.transaction():
            old = self.db.first(
                "SELECT revision,content FROM observations WHERE id=? AND space=?", (key, space)
            )
            if (old["revision"] if old and old["content"] else 0) != revision or (
                remove and not revision
            ):
                raise Busy("这条观察已更新，请重新打开图片")
            rev = (old["revision"] if old else 0) + 1
            self.db.rows(
                "INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?)",
                (key, space, rev, time.time_ns() // 1000000, None if remove else pack(data)),
            )
        self.refresh()
        return {"id": key, "revision": rev, "removed": remove}

    def write_note(self, body, raw=None, *, space="local"):
        self.refresh()
        title = clean(body.get("title"), 120, required=True)
        way = body.get("way", "素材")
        if way not in WAYS:
            raise ValueError("请选择已有分类")
        content = pack({"title": title, "way": way, **self._annotation(body)})
        revision = integer(body.get("revision", 0), 0, 2**31)
        if raw is not None:
            if revision:
                raise ValueError("新上传的图片不需要笔记版本号")
            key = "upload/" + sha256(raw).hexdigest()
            if self.db.first("SELECT 1 FROM uploads WHERE id=?", (key,)):
                return {"id": key, "duplicate": True}
            blobs = image_files(raw)
            # 保留旧上传编号。新图片按校正方向、移除元数据后的实际入库内容去重。
            key = "upload/" + sha256(blobs[0]).hexdigest()
        else:
            key = self._item(body.get("id"))["id"]
        stamp = time.time_ns() // 1000000
        created = []
        with self.lock:
            try:
                with self.db.transaction():
                    if raw is None and not self._mine(key, space):
                        raise Busy("只有上传图片的浏览器能修改原资料，请另写一条观察")
                    existing = self.db.first("SELECT revision FROM notes WHERE id=?", (key,))
                    if existing and raw is not None:
                        return {"id": key, "duplicate": True}
                    if revision != (existing[0] if existing else 0):
                        raise Busy("这张图片的笔记已更新，请重新打开再编辑")
                    if raw is not None:
                        self._upload(key, blobs, created)
                        self.db.rows("INSERT INTO uploads VALUES(?,?)", (key, stamp))
                        self.db.rows("INSERT INTO contributors VALUES(?,?)", (key, space))
                    self.db.rows(
                        "INSERT OR REPLACE INTO notes VALUES(?,?,?,?)",
                        (key, revision + 1, stamp, content),
                    )
            except BaseException:
                for file in created:
                    file.unlink(missing_ok=True)
                raise
        self.refresh()
        return {"id": key, "revision": revision + 1, "duplicate": False}

    def learn(self, body, *, space="local"):
        """同一做法在两个不同主体上成立后，保存可复用的原理和证据。"""
        self.refresh()
        if body.get("confirmed") is not True:
            raise ValueError("请先核对两张图片的主体与可见依据")
        post = clean(body.get("post"), 8, required=True)
        if post not in self.net.posts:
            raise ValueError("请选择方法负责的设计环节")
        limits = {"name": 40, "why": 220, "check": 160, "how": 350, "when": 120, "not_when": 120}
        fields = {k: clean(body.get(k), n, required=True) for k, n in limits.items()}
        terms = list(
            dict.fromkeys(w for w in re.split(r"[\s,，、]+", clean(body.get("terms", ""), 160)) if w)
        )
        if ("terms" in body and not terms) or len(terms) > 12 or any(len(t) > 24 for t in terms):
            raise ValueError("请填写 1 至 12 个检索词，每个不超过 24 个字")
        refs = body.get("examples")
        if not isinstance(refs, list) or len(refs) != 2 or not all(isinstance(v, dict) for v in refs):
            raise ValueError("请选择两张不同主体的图片")
        examples = []
        for ref in refs:
            example = {
                k: clean(ref.get(k), n, required=True)
                for k, n in (("subject", 50), ("say", 160), ("see", 240))
            }
            example["pic"] = self._item(ref.get("pic"))["id"]
            examples.append(example)

        def simplified(s):
            return re.sub(r"[\W_]+", "", normalize(s))

        for k in ("pic", "subject", "see"):
            distinct = {simplified(v[k]) for v in examples}
            if len(distinct) < 2 or "" in distinct:
                raise ValueError("需要两张不同图片、不同主体及各自可见的细节")
        name = simplified(fields["name"])
        if not name:
            raise ValueError("请填写方法名称")
        code = post + "-" + secrets.token_hex(5)
        entry = {
            **fields,
            "terms": terms,
            "post": post,
            "examples": examples,
            "additional": [],
            "id": code,
            "local": True,
            "status": "在用",
            "support": {"pics": 2, "subjects": 2},
        }
        with self.lock, self.db.transaction():
            if any(simplified(v) == name for v in self.names.values()) or self.db.first(
                "SELECT 1 FROM learned WHERE name=?", (name,)
            ):
                raise Busy("已有同名方法，请先核对现有条目")
            self.db.rows(
                "INSERT INTO learned VALUES(?,?,?,?)", (code, name, int(time.time()), pack(entry))
            )
            self.db.rows("INSERT INTO contributors VALUES(?,?)", (code, space))
            self.db.log("提炼方法", code, post=post)
        self.refresh()
        return self.method(code, space)

    def use_method(self, body, *, space="local"):
        self.refresh()
        key = clean(body.get("id"), 60, required=True)
        active = body.get("active")
        if type(active) is not bool or not self.methods.get(key, {}).get("local"):
            raise ValueError("仅能调整在本站提炼的方法")
        with self.db.transaction():
            self.net.refresh()
            if not self._mine(key, space):
                raise Busy("只有收录该方法的浏览器能调整使用状态")
            current = self.net.status(key)
            if body.get("status") != current:
                raise Busy("使用状态已更新，请重新打开")
            action(self.net, "auto" if active else "pause", key, "站内成员在方法详情调整使用状态")
        return self.method(key, space)

    def find_methods(self, query="", layer="", favorite=None, *, pictures=None, contributor=None):
        query = clean(query)
        if layer not in ("", "创意", "元素", "表现"):
            raise ValueError("未知方法分类")
        allowed = None if favorite is None else {key: i for i, key in enumerate(strings(favorite, 500))}
        traces = {}
        exact, excluded = split_query(query)
        if exact:
            photos = self.search(query=query, limit=7)["pictures"] if pictures is None else pictures
            traces = match_methods(self, exact, photos, layer)
        elif excluded and pictures is not None:
            # 只有排除条件时，图库保留原有排序，不推荐没有正向依据的方法。
            return []
        self.refresh()
        with self.lock, self.db.mutex:
            own = self._contributed(contributor) if contributor else None
            order = list(traces)
            if len(exact) <= 40:
                first = [
                    k
                    for k, m in self.methods.items()
                    if exact and exact in normalize(k + " " + m["name"])
                ]
                order = list(
                    dict.fromkeys(
                        first + order + [k for k, doc in self.method_docs.items() if exact in doc]
                    )
                )
            if exact and len(exact) >= 2 and exact.upper() not in self.methods:
                # 只有本机明确关联、并且原文命中时，才把笔记作为新的检索依据。
                contributions = [
                    (key, item)
                    for key, entries in self.observations.items()
                    for item in entries.values()
                ]
                for pid, note in [*self.notes.items(), *contributions]:
                    if (
                        pid in self.rows
                        and note["methods"]
                        and exact
                        in normalize(" ".join(note.get(f, "") for f in ("title", "tags", "insight")))
                    ):
                        for key in note["methods"]:
                            if key not in order:
                                order.append(key)
                            traces.setdefault(key, [exact])
            if not exact:
                if allowed is None:
                    order.sort(key=lambda k: not self.methods[k].get("local"))
                else:
                    order.sort(key=lambda k: allowed.get(k, len(allowed)))
            choices = []
            for k in order:
                if excluded and any(word in self.method_docs.get(k, "") for word in excluded):
                    continue
                if own is not None and k not in own:
                    continue
                short = self._method(k)
                if layer and layer != short["layer"] or (allowed is not None and k not in allowed):
                    continue
                if short["status"] != "在用" and allowed is None and own is None:
                    continue
                refs = self._related(k)
                choices.append(
                    {
                        **short,
                        "count": len(refs),
                        "matched": traces.get(k, []),
                        "cover": self.rows[refs[0]] if refs else None,
                    }
                )
            return choices

    def _excerpt(self, key, terms):
        """只显示来自现有材料的原文。标题已经足够时不给卡片增加一行。"""
        title = normalize(self.rows[key]["title"])
        terms = [word for word in terms if len(word) <= 40 and word not in title]
        if not terms:
            return ""
        row = self.base.get(key, {})
        note = self.notes.get(key, {})
        fields = [
            row.get("core"),
            note.get("tags"),
            note.get("insight"),
            *(v[f] for v in self.observations.get(key, {}).values() for f in ("tags", "insight")),
            row.get("idea"),
            row.get("purpose"),
            *row.get("also", []),
            *row.get("tags", []),
            *(v[f] for v in row.get("keys", []) for f in ("see", "why")),
            *(self.names[k] for k in self.rows[key]["methods"]),
        ]
        text = max(
            (v for v in fields if v), key=lambda v: sum(w in normalize(v) for w in terms), default=""
        )
        excerpt = normalize(text)
        index = min((excerpt.index(w) for w in terms if w in excerpt), default=-1)
        if index < 0:
            return ""
        start = max(0, index - 4)
        return ("…" if start else "") + text[start : start + 64].strip()

    def search(
        self,
        query="",
        *,
        way="",
        source="",
        shape="",
        method="",
        favorite=None,
        contributor=None,
        offset=0,
        limit=36,
        order="featured",
        seed=0,
    ):
        query = clean(query)
        if (
            any(not isinstance(v, str) for v in (way, source, shape, method, order))
            or way
            and way not in WAYS
            or source
            and source not in SOURCES
            or shape not in ("", "landscape", "square", "portrait")
            or order not in ("featured", "shuffle", "newest")
            or method
            and method not in self.methods
        ):
            raise ValueError("请检查筛选条件")
        integer(limit, 1, 60)
        integer(offset, 0, 1_000_000)
        integer(seed, 0, 2**31)
        allowed = (
            None if favorite is None else {key: i for i, key in enumerate(strings(favorite, 10000))}
        )
        self.refresh()
        with self.lock:
            keys = list(self.rows)
            if method:
                keys = self._related(method)
            if allowed is not None:
                keys = [k for k in keys if k in allowed]
            if contributor:
                own = self._contributed(contributor)
                keys = [k for k in keys if k in own]
            if way:
                keys = [k for k in keys if self.rows[k]["way"] == way]
            if source:
                keys = [k for k in keys if self.rows[k]["source"] == source]
            if shape:

                def matches(row):
                    w, h = row["width"], row["height"]
                    return (
                        w
                        and h
                        and shape
                        == ("landscape" if w > h * 1.08 else "portrait" if h > w * 1.08 else "square")
                    )

                keys = [k for k in keys if matches(self.rows[k])]

            def featured(k):
                return (self.priority.get(k, 10000), k.split("/")[1])

            excerpts = {}
            positive, excluded = split_query(query)
            if excluded:
                keys = [
                    k
                    for k in keys
                    if not any(word in self.note_docs.get(k, self.docs.get(k, "")) for word in excluded)
                ]
            by_id = next((k for k in self.methods if positive and k.lower() == positive), None)
            if by_id:
                related = set(self._related(by_id))
                keys = [k for k in keys if k in related]
                keys.sort(key=featured)
            elif positive:
                keys, excerpts = rank(self, keys, positive, featured)
            elif allowed is not None and not method:
                keys.sort(key=allowed.__getitem__)
            elif not method:
                keys.sort(key=featured)
            if order == "newest":

                def recent(key):
                    observations = self.observations.get(key, {})
                    last = next(iter(observations.values()), {})
                    return max(self.notes.get(key, {}).get("updated", 0), last.get("updated", 0))

                keys.sort(key=recent, reverse=True)
            elif order == "shuffle":
                keys.sort(key=lambda k: sha256((str(seed) + k).encode()).digest())
            page = []
            for k in keys[offset : offset + limit]:
                terms = excerpts.get(k, [])
                item = {**self.rows[k], "matched": terms}
                if terms and (line := self._excerpt(k, terms)):
                    item["excerpt"] = line
                page.append(item)
            result = {"total": len(keys), "pictures": page, "more": offset + len(page) < len(keys)}
            if excluded:
                result["excluded"] = list(excluded)
                result["filterOnly"] = not positive
            return result
