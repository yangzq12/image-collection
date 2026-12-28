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

from lookup_rank import hits, tokens
from net import DATA, ROOT
from PIL import Image, ImageOps, UnidentifiedImageError
from review import action
from runtime import Busy
from storage import pack

from search_text import TextIndex, normalize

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
        self.feature_order = list(self.featured)
        self.priority = {k: i for i, k in enumerate(self.feature_order)}
        self.docs = {k: normalize(self._text(k)) for k in self.base}
        self.index = TextIndex(self.docs)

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
                *(self.names[m] for m in card["methods"]),
            ]
        )

    def refresh(self):
        # 网站与智能体都能读到刚提交的笔记和方法，共用同一套索引。
        with self.lock, self.db.mutex:
            self.net.refresh()
            stamp = (*self.db.first("SELECT count(*),sum(revision) FROM notes"), self.net.learned)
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
            evidence = defaultdict(list)
            for mid, method in self.methods.items():
                if method.get("local"):
                    for example in method["examples"]:
                        evidence[example["pic"]].append(mid)
            changed = (self.notes.keys() | evidence.keys()) & self.rows.keys()
            for key in changed:
                note = self.notes.get(key, {})
                original = self.rows[key]
                methods = list(
                    dict.fromkeys(self.references.get(key, []) + evidence[key] + note.get("methods", []))
                )
                self.rows[key] = {
                    **original,
                    "way": note.get("way", original["way"]),
                    "title": note.get("title", original["title"]),
                    "methods": methods,
                }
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

    def summary(self):
        self.refresh()
        with self.lock, self.db.mutex:
            return {
                "pictures": len(self.rows),
                "methods": [self._method(k) for k in self.methods],
                "posts": [{k: v[k] for k in ("id", "name", "layer")} for v in self.net.posts.values()],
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
            list(self.local_cases[key])
            + [r["pic"] for r in m["examples"] + m["additional"]]
            + self.cases[key]
        )
        return [k for k in dict.fromkeys(ids) if k in self.rows]

    def method(self, key):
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
            }

    def detail(self, key):
        self.refresh()
        with self.lock, self.db.mutex:
            item = self._item(key)
            record = self.base.get(key, {})
            note = self.notes.get(key)
            nearby = list(
                dict.fromkeys(p for m in item["methods"] for p in self._related(m) if p != key)
            )
            if len(nearby) < 5:
                scores = self.index.scores(record.get("core", item["title"]))
                nearby.extend(p for p, _ in scores.most_common(12) if p != key and p not in nearby)
            return {
                **item,
                "record": record,
                "note": note,
                "methods": [self._method(k) for k in item["methods"]],
                "similar": [self.rows[p] for p in nearby[:5]],
            }

    def prompt(self, key):
        """只在网站登录后按需查看。本机资料不进入公开索引、模型上下文或 MCP。"""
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

    def write_note(self, body, raw=None):
        self.refresh()
        title = clean(body.get("title"), 120, required=True)
        way = body.get("way", "素材")
        methods = strings(body.get("methods", []), 3)
        if way not in WAYS or not set(methods) <= self.methods.keys():
            raise ValueError("请选择已有分类和方法")
        content = pack(
            {
                "title": title,
                "way": way,
                "tags": clean(body.get("tags", ""), 200),
                "insight": clean(body.get("insight", ""), 1500),
                "methods": methods,
            }
        )
        revision = integer(body.get("revision", 0), 0, 2**31)
        if raw is not None:
            if revision:
                raise ValueError("新上传的图片不需要笔记版本号")
            key = "upload/" + sha256(raw).hexdigest()
            if self.db.first("SELECT 1 FROM uploads WHERE id=?", (key,)):
                return {"id": key, "duplicate": True}
            blobs = image_files(raw)
        else:
            key = self._item(body.get("id"))["id"]
        stamp = time.time_ns() // 1000000
        created = []
        with self.lock:
            try:
                with self.db.transaction():
                    existing = self.db.first("SELECT revision FROM notes WHERE id=?", (key,))
                    if existing and raw is not None:
                        return {"id": key, "duplicate": True}
                    if revision != (existing[0] if existing else 0):
                        raise Busy("这张图片的笔记已更新，请重新打开再编辑")
                    if raw is not None:
                        self._upload(key, blobs, created)
                        self.db.rows("INSERT INTO uploads VALUES(?,?)", (key, stamp))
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

    def learn(self, body):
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
            dict.fromkeys(w for w in re.split(r"[\s,，、]+", clean(body.get("terms"), 160)) if w)
        )
        if not 1 <= len(terms) <= 12 or any(len(t) > 24 for t in terms):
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
            self.db.log("提炼方法", code, post=post)
        self.refresh()
        return self.method(code)

    def use_method(self, body):
        self.refresh()
        key = clean(body.get("id"), 60, required=True)
        active = body.get("active")
        if type(active) is not bool or not self.methods.get(key, {}).get("local"):
            raise ValueError("仅能调整在本站提炼的方法")
        with self.db.transaction():
            self.net.refresh()
            current = self.net.status(key)
            if body.get("status") != current:
                raise Busy("使用状态已更新，请重新打开")
            action(self.net, "auto" if active else "pause", key, "站内成员在方法详情调整使用状态")
        return self.method(key)

    def find_methods(self, query="", layer="", favorite=None):
        query = clean(query)
        if layer not in ("", "创意", "元素", "表现"):
            raise ValueError("未知方法分类")
        allowed = None if favorite is None else set(strings(favorite, 500))
        traces = {}
        if query:
            ranked = self.rt.find_methods(query, 8, layer, True)
            # 交错三个岗位层次，让完整需求的检索结果覆盖各环节。
            for i in range(8):
                for group in ranked["groups"]:
                    if i < len(group["methods"]):
                        row = group["methods"][i]
                        traces[row["id"]] = (
                            row["rule"] or row["matched"] or (row["related"] or {}).get("words", [])
                        )
        exact = normalize(query)
        self.refresh()
        with self.lock, self.db.mutex:
            order = list(traces)
            if not query or len(exact) <= 40:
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
                for pid, note in self.notes.items():
                    if (
                        pid in self.rows
                        and note["methods"]
                        and exact in normalize(" ".join(note[f] for f in ("title", "tags", "insight")))
                    ):
                        for key in note["methods"]:
                            if key not in order:
                                order.append(key)
                            traces.setdefault(key, [query])
            if not query:
                order.sort(key=lambda k: not self.methods[k].get("local"))
            choices = []
            for k in order:
                short = self._method(k)
                if layer and layer != short["layer"] or (allowed is not None and k not in allowed):
                    continue
                if query and short["status"] != "在用" and allowed is None:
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

    def search(
        self,
        query="",
        *,
        way="",
        source="",
        shape="",
        method="",
        favorite=None,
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
        allowed = None if favorite is None else set(strings(favorite, 10000))
        self.refresh()
        with self.lock:
            keys = list(self.rows)
            if method:
                keys = self._related(method)
            if allowed is not None:
                keys = [k for k in keys if k in allowed]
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
            by_id = next((k for k in self.methods if query and k.lower() == query.lower()), None)
            if by_id:
                related = set(self._related(by_id))
                keys = [k for k in keys if k in related]
                keys.sort(key=featured)
            elif query:
                norm = normalize(query)
                parts = tokens(query)
                scores = self.index.scores(query)
                for key in self.note_docs:
                    scores.pop(key, None)
                scores.update(self.note_index.scores(query))
                matches = {
                    word: {
                        k
                        for idx in (self.index, self.note_index)
                        for k, _ in idx.table.get(word, ())
                        if idx is self.note_index or k not in self.note_docs
                    }
                    for word in parts
                }
                ranked = []
                for key in keys:
                    if (
                        key not in scores
                        and len(norm) > 1
                        and norm != key
                        and norm not in (self.note_docs.get(key) or self.docs.get(key, ""))
                    ):
                        continue
                    text = self.note_docs[key] if key in self.note_docs else self.docs[key]
                    exact = norm in text or norm == key
                    terms = (
                        [query]
                        if exact
                        else hits(parts, {word for word in parts if key in matches[word]})
                    )
                    if not terms:
                        continue
                    excerpts[key] = terms[:3]
                    ranked.append(
                        (
                            key,
                            scores[key]
                            + (1000 if exact else 0)
                            + (35 if norm in normalize(self.rows[key]["title"]) else 0),
                        )
                    )
                keys = [k for k, score in sorted(ranked, key=lambda p: (-p[1], featured(p[0])))]
            elif not method:
                keys.sort(key=featured)
            if order == "newest":
                keys.sort(key=lambda k: -self.notes.get(k, {}).get("updated", 0))
            elif order == "shuffle":
                keys.sort(key=lambda k: sha256((str(seed) + k).encode()).digest())
            page = [
                {**self.rows[k], "matched": excerpts.get(k, [])} for k in keys[offset : offset + limit]
            ]
            return {"total": len(keys), "pictures": page, "more": offset + len(page) < len(keys)}
