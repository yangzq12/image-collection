"""只供已登录网页使用的思路入口。内部 MCP 管理和分步协议不向外转发。"""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from contextlib import closing
from urllib.parse import urlsplit
import urllib.error
import urllib.request

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
sys.path.insert(0, str(ROOT / "think"))
from preflight import with_checks
from series import summary
from revision import proof
import picture_library

TRIALS = ROOT / "data/think/showcase"
EXAM = ROOT / "docs/evaluation"
PORT = int(os.environ.get("THINK_PORT", "3397"))
GET = re.compile(r"(?:health|net|(?:trial-)?recent(?:\?offset=\d{1,6})?|(?:trial-)?job/[a-zA-Z0-9_-]{16,64}|"
                 r"(?:result|guide|trial-result|trial-guide)/[a-f0-9]{32}|(?:trial-)?series/[a-f0-9]{32}(?:\?offset=\d{1,6})?)")
POST = {"create", "retry", "stop", "credit", "guide", "guide-step", "find-methods",
        "trial-create", "trial-stop", "trial-retry", "trial-select", "trial-guide", "trial-submit"}
ID = re.compile(r"[a-z0-9-]{1,32}")
VIEWER = re.compile(r"[a-f0-9]{32}")
IMAGE = re.compile(r"([a-z0-9-]{1,32})/([ab])")
STATIC = {
    "/think": ("think.html", "text/html"),
    "/think/": ("think.html", "text/html"),
    "/think/app.js": ("think.js", "text/javascript"),
    "/think/guide.js": ("guide.js", "text/javascript"),
    "/think/guide.css": ("guide.css", "text/css"),
    "/think/learning.css": ("learning.css", "text/css"),
    "/think/learning.js": ("learning.js", "text/javascript"),
    "/think/series.js": ("series.js", "text/javascript"),
    "/think/series.css": ("series.css", "text/css"),
    "/think/revision.js": ("revision.js", "text/javascript"),
    "/think/revision.css": ("revision.css", "text/css"),
    "/think/lookup.js": ("lookup.js", "text/javascript"),
    "/think/lookup.css": ("lookup.css", "text/css"),
    "/think/compare.js": ("compare.js", "text/javascript"),
    "/think/compare.css": ("compare.css", "text/css"),
    "/think/trial.js": ("trial.js", "text/javascript"),
    "/think/trial.css": ("trial.css", "text/css"),
    "/think/app.css": ("think.css", "text/css"),
    "/think/brand.css": ("brand.css", "text/css"),
}
# 每个进程一次性读取同一套脚本与样式。更新测试代码时，已上线的页面不会混用两套文件。
ASSETS = {name: (WEB / name).read_bytes() for name, _ in set(STATIC.values())
          if (WEB / name).is_file() and not (WEB / name).is_symlink()}
GUIDE_IMAGES = {"/think/examples/" + name + ".png": "examples/" + name + ".png"
                for name in ("return-type", "return-platform", "umbrella-whale", "umbrella-catch",
                             "breakfast-before", "breakfast", "exchange")}
POLICY = ("default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; "
          "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; form-action 'self'")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def approved(origin, host):
    """同源浏览器请求和本机 CLI。反向代理部署须保留原始 Host。"""
    if not origin:
        return True
    try:
        u = urlsplit(origin)
        return bool(host and u.scheme in ("http", "https") and u.netloc.lower() == host.lower())
    except ValueError:
        return False


def forward(path, payload=None):
    if (payload is None and not GET.fullmatch(path)) or (payload is not None and path not in POST):
        return 404, {"error": "没有此功能"}
    try:
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() if payload is not None else None
    except (ValueError, RecursionError):
        return 400, {"error": "请检查答案中的数值和特殊字符"}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/" + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with HTTP.open(req, timeout=12) as response:
            return response.status, json.loads(response.read(2 << 20))
    except urllib.error.HTTPError as err:
        with err:
            if err.code in (400, 403, 404, 409, 413, 429, 503):
                try:
                    return err.code, {"error": json.loads(err.read(8192))["error"]}
                except (KeyError, ValueError, TypeError):
                    pass
    except (OSError, ValueError):
        pass
    return 502, {"error": "思路服务暂时没有响应，请稍后重试"}


def read(file, default):
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else default


def examples():
    auto = read(WEB / "examples.json", [])
    if auto:
        auto[0].update(label="面馆灯箱", source="开发版自动写作 · 文字样例")
    guided = read(WEB / "examples/return.json", None)
    if guided:
        auto.append(guided)
    rounds = read(WEB / "examples/umbrella.json", [])
    images = read(WEB / "examples/umbrella-art.json", [])
    for index, r in enumerate(rounds):
        r["series"] = {**summary(r, index+1), "total": len(rounds), "example": "umbrella"}
        r["art"] = {str(v["index"]): v for v in images if v["round"] == index}
        auto.append(r)
    return [with_checks(r, r.pop("previous", ())) for r in auto]


def trial_examples():
    """试用流程重放后另配示意图。保留修改前后，原文字交付不作改动。"""
    results = read(WEB/"examples/trial.json", [])
    for row in read(WEB/"examples/trial-art.json", []):
        target = results[row["example"]]
        target.setdefault("art", {}).setdefault(str(row["index"]), []).append(row)
    return results


def revise(payload):
    """用网页已有的只读成稿入口核对校样。修改的文字不转交给写手或历史。"""
    ref = payload.get("ref")
    if not isinstance(ref, str):
        return 400, {"error": "请选择原稿"}
    if re.fullmatch(r"demo-\d", ref):
        rows = examples()
        n = int(ref[-1])
        if n >= len(rows):
            return 404, {"error": "没有这份样稿"}
        result = rows[n]
    elif ref in ("six-breakfast","six-exchange"):
        n = 0 if ref == "six-breakfast" else 1
        rows = trial_examples()
        if n >= len(rows):
            return 404, {"error":"没有这份试用样稿"}
        result = rows[n]
    elif re.fullmatch("(?:six-)?[a-f0-9]{32}", ref):
        status, result = forward(("trial-result/"+ref[4:]) if ref.startswith("six-") else "result/"+ref)
        if status != 200:
            return status, result
    else:
        return 400, {"error": "稿号不正确"}
    try:
        return 200, proof(result, payload)
    except ValueError as exc:
        return 400, {"error": str(exc)}


def learning():
    """只读已发布的复核摘要，不读自由文件名、运行时账本及未完成批次。"""
    doc = read(ROOT / "data/think/learn/rounds/catalog.json", {})
    for method in doc.get("methods", []):
        for item in method["examples"]:
            if not re.fullmatch(r"[a-z0-9-]+/[0-9a-f]{16}", item["pic"]):
                return {}
            source, key = item["pic"].split("/")
            thumb = ROOT / "data/observe/thumbs" / source / (key + ".jpg")
            full = ROOT / "library" / source / key[:2] / (key + ".jpg")
            item["thumbnail"] = thumb.is_file() and not thumb.is_symlink()
            item["full"] = full.is_file() and not full.is_symlink()
    return doc


def example_image(path):
    if path not in GUIDE_IMAGES:
        return None
    file = WEB / GUIDE_IMAGES[path]
    if file.is_symlink() or not file.is_file():
        return None
    raw = file.read_bytes()
    records = read(WEB / "examples/return.json", {})
    digest = hashlib.sha256(raw).hexdigest()
    images = records.get("art", []) + read(WEB / "examples/umbrella-art.json", [])
    images.extend(read(WEB / "examples/trial-art.json", []))
    if any(row["path"] == path and row["sha256"] == digest for row in images):
        return raw
    return None


def draft(idea):
    """还原当时展示的五项内容，不把写作过程、任务信息或评审之外的字段传给浏览器。"""
    if "创意" not in idea:
        return {**{k: idea[k] for k in ("truth", "picture", "line")},
                **{k: [{f: p[f] for f in ("design", "why")} for p in idea[k]] for k in ("elements", "look")}}
    def fields(layer):
        return [{"design": slot["决定"], "why": slot["为什么"]} for slot in idea[layer].values()]
    creative = idea["创意"]
    return {"truth": creative["靠的真相"], "picture": creative["画面"], "line": creative["主要的一句字"],
            "elements": fields("元素"), "look": fields("表现")}


def exam(qid):
    """题号只用于比对。只从已经核验和公开的正式文字记录中读取。"""
    if not re.fullmatch("F(?:0[1-9]|[1-3][0-9]|40)|H0[1-8]", qid):
        return 404, {"error": "没有这个题号"}
    try:
        index = read(EXAM / "index.json", {})
        source = (EXAM / "official.jsonl").read_bytes()
        if hashlib.sha256(source).hexdigest() != index["stages"]["official"]["sha256"]:
            raise ValueError()
        for line in source.decode("utf-8").splitlines():
            row = json.loads(line)
            if row["qid"] != qid:
                continue
            arms = {name: [draft(i) for i in row["arms"][name]["ideas"]]
                    for name in ("system", "general", "again") if name in row["arms"]}
            results = {}
            for name in ("general", "again"):
                if name in row["comparisons"]:
                    result = row["comparisons"][name]
                    allowed = ("why", "best", "order", "risk") if name == "general" else ("why", "order", "groups")
                    results[name] = {k: result[k] for k in ("count", "size", "winner") if k in result}
                    results[name]["votes"] = [{k: v[k] for k in allowed} for v in result["votes"]]
            dropped = {k: [{"post": x["post"], "reason": x["reason"]} for x in row["arms"][k].get("dropped", [])]
                       for k in ("system", "again") if k in row["arms"]}
            return 200, {"id": qid, "topic": row["brief"], "arms": arms, "comparisons": results,
                         "dropped": dropped}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 503, {"error": "正在校验原始稿件，请稍后再试"}
    return 404, {"error": "没有这个题号"}


def trials():
    def available(row):
        return (len(row.get("entries", [])) == 2
                and all(media(entry.get("file", "")) for entry in row["entries"]))
    manifest = TRIALS / "manifest.json"
    if os.environ.get("THINK_PREVIEW"):
        preview = Path(os.environ["THINK_PREVIEW"])
        if preview.is_file():
            manifest = preview
    return {row["id"]: row for row in read(manifest, [])
            if ID.fullmatch(row["id"]) and available(row)}


def media(name):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]+\.(png|jpg|webp)", name):
        return None
    file = TRIALS / name
    return file if not file.is_symlink() and file.is_file() else None


def votes_file():
    return Path(os.environ.get("THINK_VOTES", TRIALS / "votes.sqlite3"))


def variant(trial, viewer):
    return hashlib.sha256((trial + "/" + viewer).encode()).hexdigest()[0] in "89abcdef"


def study(headers, payload=None):
    """同一浏览器每题保留第一次选择。揭晓前接口不返回分组、文件名和文字答案。"""
    viewer = headers.get("X-Study", "")
    if not VIEWER.fullmatch(viewer):
        return 400, {"error": "未能识别本次盲选"}
    all_rows = trials()
    if not all_rows:
        return 200, {"rows": []}
    user = hashlib.sha256(viewer.encode()).hexdigest()
    votes = {}
    if payload is not None or votes_file().is_file():
        votes = record(votes_file(), user, viewer, all_rows, payload)
        if votes is None:
            return 400, {"error": "请选一张图"}
    notes = {n["id"]: n for n in read(WEB / "production-notes.json", [])}
    out = []
    for tid, trial in all_rows.items():
        row = {"id": tid, "topic": trial["topic"], "ratio": trial["ratio"]}
        note = notes.get(tid, {})
        if note.get("notice"):
            row["notice"] = note["notice"]
        if tid in votes:
            row["vote"] = votes[tid]
            by_file = {x["sha256"]: x["review"] for x in note.get("reviews", [])}
            for side, index in (("a", 0), ("b", 1)):
                design = trial["entries"][index ^ variant(tid, viewer)]
                row[side] = {k: design[k] for k in ("source", "picture", "line")}
                if review := by_file.get(design.get("sha256")):
                    row[side]["review"] = review
                if design.get("prompt"):
                    row[side]["prompt"] = design["prompt"]
                if design.get("pixels"):
                    row[side]["pixels"] = design["pixels"]
        out.append(row)
    data = {"rows": out}
    if votes_file().resolve() == (ROOT / "data/think/dev/staging/votes.sqlite3").resolve():
        data["preview"] = True
    return 200, data


def record(file, user, viewer, all_rows, payload):
    # 只保留匿名摘要。若只存左右，不存当时的来源，日后无法还原每题的结果。
    with closing(sqlite3.connect(file, timeout=5)) as db, db:
        if payload is not None:
            db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS votes(
            participant TEXT, trial TEXT, side TEXT, created INTEGER DEFAULT (unixepoch()),
            PRIMARY KEY(participant, trial))""")
        if payload is not None:
            k, side = payload.get("id"), payload.get("side")
            if not isinstance(k, str) or k not in all_rows or side not in ("a", "b"):
                return None
            if "source" not in {x[1] for x in db.execute("PRAGMA table_info(votes)")}:
                db.execute("ALTER TABLE votes ADD COLUMN source TEXT")
            index = int(side == "b") ^ variant(k, viewer)
            source = all_rows[k]["entries"][index]["source"]
            db.execute("INSERT OR IGNORE INTO votes(participant, trial, side, source) VALUES(?,?,?,?)",
                       (user, k, side, source))
        return dict(db.execute("SELECT trial,side FROM votes WHERE participant=?", (user,)))


def picture(path, viewer):
    match = IMAGE.fullmatch(path)
    if not match or not VIEWER.fullmatch(viewer):
        return None
    trial, side = match.groups()
    row = trials().get(trial)
    if not row:
        return None
    index = int(side == "b") ^ variant(trial, viewer)
    return media(row["entries"][index]["file"])


def page_mode(raw):
    """无媒体的克隆仍展示完整文字，未恢复的图组不提供盲选。"""
    flags = []
    if not (ROOT / "data/observe/thumbs").is_dir():
        flags.append('data-no-photos="1"')
    if not all((WEB / name).is_file() and not (WEB / name).is_symlink() for name in GUIDE_IMAGES.values()):
        flags.append('data-no-art="1"')
    if not picture_library.available():
        flags.append('data-no-comparison="1"')
    return raw.replace(b"<body>", ("<body " + " ".join(flags) + ">").encode(), 1) if flags else raw


def get(handler, path):
    if path in STATIC:
        name, content = STATIC[path]
        if name in ASSETS:
            raw = ASSETS[name]
            if name == "think.html":
                raw = page_mode(raw)
            return handler.reply(200, raw, content + "; charset=utf-8",
                                 Content_Security_Policy=POLICY, Cache_Control="no-cache")
    if path in GUIDE_IMAGES:
        raw = example_image(path)
        if raw:
            return handler.reply(200, raw, "image/png", Cache_Control="private, no-cache")
    if path.startswith("/think/compare/"):
        body = picture_library.photo(path.removeprefix("/think/compare/"))
        if body:
            return handler.reply(200, body, "image/jpeg", Cache_Control="private, max-age=3600")
        return handler.reply(404, {"error":"没有这张图"})
    if path.startswith("/think/trial/"):
        file = picture(path.removeprefix("/think/trial/"), handler.headers.get("X-Study", ""))
        if file:
            mime = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}
            return handler.reply(200, file.read_bytes(), mime[file.suffix], Cache_Control="private, no-store")
    if path.startswith("/api/think/"):
        route = handler.path.removeprefix("/api/think/")
        if route == "study":
            return handler.reply(*study(handler.headers), Cache_Control="no-store")
        if route == "picture-study":
            return handler.reply(200, picture_library.manifest(), Cache_Control="private, no-store")
        if route.startswith("picture-study/"):
            row = picture_library.reveal(route.removeprefix("picture-study/"))
            return handler.reply(200 if row else 404, row or {"error":"没有这组比较"}, Cache_Control="private, no-store")
        if route == "trial-kit":
            catalog = read(ROOT / "data/think/learn/info/catalog.json", {})
            return handler.reply(200, {"examples": trial_examples(),
                                      "extra": [{**x, "terms": catalog["terms"][x["id"]], "trial": True}
                                                for x in catalog.get("items", [])],
                                      "counts": catalog.get("counts", {})}, Cache_Control="private, no-store")
        if route == "examples":
            return handler.reply(200, examples(), Cache_Control="no-store")
        if route == "learning":
            return handler.reply(200, learning(), Cache_Control="private, no-store")
        if route == "report":
            return handler.reply(200, read(WEB / "results.json", {}), Cache_Control="no-store")
        if route.startswith("exam/"):
            return handler.reply(*exam(route.removeprefix("exam/")), Cache_Control="no-store")
        return handler.reply(*forward(route), Cache_Control="no-store")
    return handler.reply(404, {"error": "没有这个页面"})


def post(handler, payload):
    if handler.headers.get("X-Image-Library") != "1" or not approved(
            handler.headers.get("Origin"), handler.headers.get("Host")):
        return handler.reply(403, {"error": "仅接受图片知识库页面发出的写入请求"})
    if not isinstance(payload, dict):
        return handler.reply(400, {"error": "内容格式不正确"})
    route = handler.path.removeprefix("/api/think/")
    if route == "proof":
        return handler.reply(*revise(payload), Cache_Control="no-store")
    if route == "study":
        return handler.reply(*study(handler.headers, payload), Cache_Control="no-store")
    return handler.reply(*forward(route, payload), Cache_Control="no-store")
