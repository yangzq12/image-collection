"""本机运行资料的私有快照。只恢复到全新的目录，不替换现有记录，不包含认证文件。"""
import argparse
from contextlib import closing, contextmanager, ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import llm
from net import Net
import review

STATE = "data/think/state.sqlite3"
TRIAL = "data/think/state.trial.sqlite3"
VOTES = "data/think/showcase/votes.sqlite3"
LEDGER = "data/think/calls.jsonl"
CACHE = "data/think/cache"
GALLERY = ("data/pictures.json", "data/marks.json", "data/observe/pairs.json",
           "data/observe/redrawn.json", "data/observe/picks.json", "data/observe/restore-prompts.json")
DETAIL = "inventory.json"
SERVER = ("data/think/items.json", "data/think/posts.json", "data/think/links.json",
          "data/think/showcase/manifest.json", "data/think/learn/info/catalog.json")
FORMAT = "image-collection-private-1"
CACHE_FILE = re.compile(r"data/think/cache/[0-9a-f]{64}\.json")
MEDIA_FILE = re.compile(r"(?:images|thumbs|data/observe/pictures|data/observe/view/redraw)/[A-Za-z0-9]+\.jpg")
SLOTS = re.compile(r"[a-f0-9]{2}")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def local(root, name):
    target = root.resolve() / name
    require(target.resolve() == target and target.is_relative_to(root.resolve()), "发现链接或越过资料目录")
    return target


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parse(data):
    def bad(_):
        raise ValueError("资料含有无效数值")
    try:
        return json.loads(data, parse_constant=bad)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise ValueError("资料中的 JSON 不完整") from None


def write(path, raw):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(raw)


def sqlite_copy(src, dst):
    """通过 SQLite 读取包含尚未归并的 WAL 在内的一致状态，不复制 wal/shm。"""
    write(dst, b"")
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro", uri=True, timeout=5)) as reader, \
            closing(sqlite3.connect(dst, isolation_level=None)) as writer:
        reader.backup(writer)
        writer.execute("PRAGMA journal_mode=DELETE")
        require(writer.execute("PRAGMA quick_check").fetchone()[0] == "ok", "数据库完整性检查失败")
        require(not writer.execute("PRAGMA foreign_key_check").fetchall(), "数据库外键核对失败")


def regular(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            "只允许普通、独立的文件")
    return path


@contextmanager
def writer_fence(root):
    """按写手顺序非阻塞地取已有分桶锁，再取账本锁。忙时立即退出，绝不重发、结算或清账。"""
    locks = local(root, CACHE + "/locks")
    ledger = local(root, LEDGER).with_suffix(".lock")

    def current():
        return sorted(p for p in locks.glob("*") if SLOTS.fullmatch(p.name)) + ([ledger] if ledger.exists() else [])

    with ExitStack() as stack:
        before = current()
        for path in before:
            f = stack.enter_context(regular(path).open("rb"))
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("写手正在使用缓存或账本，等写作结束后再备份") from None
        require(current() == before, "新增了写作锁，请稍后重试")
        yield
        require(current() == before, "备份期间写手已开始工作，请重新备份")


def replay(path):
    """独立重算所有成功、失败及尚未确认的预留。兼容最初唯一一次无预留探测。"""
    refs, charges, calls, failed = {}, 0.0, 0, 0
    if path.exists():
        with path.open("rb") as f:
            for line in f:
                row = parse(line)
                require(isinstance(row, dict) and row.get("provider") == "97API" and row.get("model") == llm.TEXT,
                        "账本渠道或模型无法核对")
                ref = row.get("ref")
                if ref is not None:
                    require(isinstance(ref, str) and re.fullmatch("[a-f0-9]{24}", ref), "账本请求编号有误")
                amount = row.get("reserve", row.get("usd", row.get("yuan", 0 if row.get("uncertain") else None)))
                require(type(amount) in (int, float) and math.isfinite(amount) and amount >= 0,
                        "账本金额不是有效数字")
                if "reserve" in row:
                    require(ref and ref not in refs and "ok" not in row, "预留编号缺失或重复")
                    refs[ref] = amount
                else:
                    require(type(row.get("ok")) is bool, "账本缺少请求状态")
                    require(ref in refs or (ref is None and "yuan" in row), "结算找不到相应预留")
                    calls += 1
                    failed += not row["ok"]
                    if not row.get("uncertain"):
                        refs.pop(ref, None)
                        charges += amount
    return {"spent": round(charges, 8), "reserved": round(sum(refs.values()), 8),
            "pending": len(refs), "limit": llm.MAX_USD, "currency": "USD", "calls": calls, "failed": failed}


def state_check(path):
    """在内存副本中重算使用、评价与应用版本需要的状态。"""
    with closing(review.snapshot(path)) as mem:
        mem.conn.execute("PRAGMA trusted_schema=OFF")
        stats = review.recount(Net(store=mem))
        tables = {r[0] for r in mem.rows("SELECT name FROM sqlite_master WHERE type='table'")}
        require({"history", "sessions", "votes", "audit", "kv"} <= tables, "缺少写作数据表")
        require(not mem.rows("PRAGMA foreign_key_check"), "写作资料引用不完整")
        if "jobs" in tables:
            count = mem.first("SELECT count(*) FROM jobs WHERE state IN ('queued','running','stopping')")[0]
            require(not count, "自动写作尚未结束，请完成后再备份")
        counts = {name: mem.first("SELECT count(*) FROM "+name)[0]
                  for name in ("sessions", "history", "audit", "guided", "jobs") if name in tables}
        return {**counts, **{k: stats[k] for k in ("topics", "ideas", "votes")}}


def vote_check(path):
    if not path.exists():
        return 0
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "看图记录不完整")
        rows = db.execute("SELECT count(*) FROM votes").fetchone()[0]
        require(db.execute("""SELECT count(*) FROM votes WHERE length(participant)=64
            AND length(trial)>0 AND side IN ('a','b')""").fetchone()[0] == rows, "看图记录有误")
        return rows


def gallery_files(home, indexes):
    """只带来原网页会显示的图片、已保存的标记和选择，不扫描旧实验整目录。"""
    docs, paths = {}, set()
    for name in set(indexes) & set(GALLERY):
        docs[name] = parse(local(home, name).read_bytes())
        paths.add(name)

    def image(base, key):
        require(isinstance(key, str) and re.fullmatch("[A-Za-z0-9]+", key), "原图库图号异常")
        paths.add(f"{base}/{key}.jpg")

    for row in docs.get("data/pictures.json", []):
        image("images", row["id"])
        image("thumbs", row["id"])
    for row in docs.get("data/observe/pairs.json", {}).get("rows", []):
        for side in ("with", "without"):
            image("data/observe/pictures", row[side])
    for key in docs.get("data/observe/redrawn.json", {}).values():
        image("data/observe/view/redraw", key)
    return paths


def validate(home, names):
    require(STATE in names, "私有快照缺少会话数据库")
    caches = {n for n in names if CACHE_FILE.fullmatch(n)}
    require(not caches or LEDGER in names, "有付费缓存却没有账本")
    for name in caches:
        obj = parse(local(home, name).read_bytes())
        require(isinstance(obj, dict), "发现无效缓存")
    budget = replay(local(home, LEDGER))
    require(budget["calls"] - budget["failed"] >= len(caches), "缓存数超过已确认的成功次数")
    gallery = gallery_files(home, names)
    allowed = ({STATE, TRIAL, VOTES, LEDGER} & names) | caches | gallery
    require(names == allowed, "资料和原图库引用不一致")
    extra = {"trial": state_check(local(home, TRIAL))} if TRIAL in names else {}
    return {**extra, "state": state_check(local(home, STATE)), "image_votes": vote_check(local(home, VOTES)),
            "budget": budget, "cache": len(caches), "gallery_files": len(gallery)}


def snapshot(root, work, gallery=False):
    notes = {}
    for name in SERVER:
        path = local(root, name)
        if path.is_file():
            notes[name] = digest(path)
    selected = set()
    with writer_fence(root):
        for name in (STATE, TRIAL, VOTES):
            path = local(root, name)
            if path.exists():
                sqlite_copy(regular(path), work / name)
                selected.add(name)
        require(STATE in selected, "请在启动后备份")
        state_check(work / STATE)
        streams = []
        if local(root, LEDGER).is_file():
            streams.append(LEDGER)
        streams.extend(CACHE+"/"+p.name for p in local(root, CACHE).glob("*.json")
                       if CACHE_FILE.fullmatch(CACHE+"/"+p.name))
        for name in streams:
            src = regular(local(root, name))
            write(work / name, src.read_bytes())
            selected.add(name)
    if gallery:
        docs = {name for name in GALLERY if local(root, name).is_file()}
        for name in docs:
            write(work / name, regular(local(root, name)).read_bytes())
        paths = gallery_files(work, docs)
        for name in sorted(paths - docs):
            src = regular(local(root, name))
            write(work / name, src.read_bytes())
        for name in docs:
            require(digest(work / name) == digest(local(root, name)), "原图库标记有变化，请重新备份")
        selected.update(paths)
    files = {name: {"bytes": (work / name).stat().st_size, "sha256": digest(work / name)} for name in sorted(selected)}
    return {"format": FORMAT, "utc": datetime.now(timezone.utc).isoformat(), "inputs": notes,
            "totals": validate(work, selected), "files": files}


def allowed(name):
    return (name in (STATE, TRIAL, VOTES, LEDGER, *GALLERY) or CACHE_FILE.fullmatch(name)
            or MEDIA_FILE.fullmatch(name))


def unpack(file, home):
    """先核验整份清单。归档不能决定去向、权限和可执行属性。"""
    with zipfile.ZipFile(file) as z:
        items = z.infolist()
        require(len(items) == len(set(z.namelist())), "包内重名")
        require(all(i.compress_type == zipfile.ZIP_STORED and i.compress_size == i.file_size
                    and not i.is_dir() and not stat.S_ISLNK(i.external_attr >> 16)
                    and i.filename == i.orig_filename and (i.filename == DETAIL or allowed(i.filename))
                    for i in items), "只接收指定范围内未压缩的普通文件")
        require(DETAIL in z.namelist(), "缺少快照清单")
        info = parse(z.read(DETAIL))
        require(info["format"] == FORMAT, "私有快照版本不同")
        names = set(z.namelist()) - {DETAIL}
        require(names == set(info["files"]), "清单和归档不一致")
        require(set(info["inputs"]) <= set(SERVER), "存在未知的基线文件")
        require(sum(i.file_size for i in items) <= os.fstat(file.fileno()).st_size, "归档文件尺寸异常")
        require(sum(i.file_size for i in items) < shutil.disk_usage(home).free, "恢复空间不足")
        for name in sorted(names):
            meta = info["files"][name]
            require(z.getinfo(name).file_size == meta["bytes"], "文件尺寸与清单不符")
            dest = local(home, name)
            write(dest, b"")
            with z.open(name) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out, length=1 << 20)
            require(digest(dest) == meta["sha256"], "归档内容与清单摘要不一致")
        require(info["totals"] == validate(home, names), "备份重算和清单统计不一致")
        return info


def verify(file, out=None, expected=None):
    """只接受可信的本机私有快照。内容核验不能证明外部文件的来源。"""
    require(file.is_file() and not file.is_symlink(), "请指定本机备份文件")
    parent = None
    if out is not None:
        require(not out.exists() and not out.is_symlink(), "只恢复到尚不存在的新目录，原目录未动")
        parent = out.parent.resolve(strict=True)
        require(parent.is_dir(), "目标父目录不可用")
    with file.open("rb") as stream, tempfile.TemporaryDirectory(prefix=".restore-", dir=parent) as tmp:
        if expected:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == expected,
                    "整体摘要与独立保留的备份摘要不一致")
            stream.seek(0)
        home = Path(tmp) / "restored"
        home.mkdir(mode=0o700)
        info = unpack(stream, home)
        if out is not None:
            for folder in home.rglob("*"):
                if folder.is_dir():
                    folder.chmod(0o700)
            require(not out.exists() and not out.is_symlink(), "恢复目标已被占用，原目录未动")
            home.rename(out)
        return info


def create(root=ROOT, *, gallery=False):
    directory = local(root, "data/think/private")
    directory.mkdir(exist_ok=True, mode=0o700, parents=True)
    require(directory.stat().st_mode & 0o077 == 0, "私有目录权限需仅所有者可访问")
    name = datetime.now(timezone.utc).strftime("state-%Y%m%d-%H%M%S-") + secrets.token_hex(4) + ".zip"
    final = directory / name
    with tempfile.TemporaryDirectory(prefix=".writing-", dir=directory) as tmp:
        area = Path(tmp)
        info = snapshot(root, area, gallery)
        part = area / "backup.part"
        write(part, b"")
        with part.open("wb") as raw:
            with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr(DETAIL, json.dumps(info, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                for relative in sorted(info["files"]):
                    z.write(area / relative, relative)
            raw.flush()
            os.fsync(raw.fileno())
        require(verify(part) == info, "写入后整包核验失败")
        os.link(part, final)
        with_directory = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(with_directory)
        finally:
            os.close(with_directory)
    return final, info


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="operation", required=True)
    save = cmd.add_parser("create", help="生成和回读本机私有备份，权限 600")
    save.add_argument("--gallery", action="store_true", help="附带原图片集和观察库旧网页实际引用的图片与标记")
    for act in ("check", "restore"):
        reader = cmd.add_parser(act, help="核验本机备份" if act == "check" else "仅恢复到不存在的新目录")
        reader.add_argument("file", type=Path)
        reader.add_argument("--sha256", help="另行保存的整包摘要")
        if act == "restore":
            reader.add_argument("--to", required=True, type=Path, help="新目录的路径")
    args = parser.parse_args()
    if args.operation == "create":
        file, info = create(gallery=args.gallery)
    else:
        file = args.file
        info = verify(file, getattr(args, "to", None), args.sha256)
    print("私有快照", file, info["utc"])
    print("SHA256", digest(file))
    print("文件数", len(info["files"]), "体积", round(file.stat().st_size / 1048576, 2), "MiB")
    print("重算统计", json.dumps(info["totals"], ensure_ascii=False))
    for name, checksum in info["inputs"].items():
        path = local(ROOT, name)
        if not path.is_file() or digest(path) != checksum:
            print("当前基线文件尚未同步或不同，切换前需核对", name)
    if args.operation == "restore":
        print("已解出到新目录", args.to, "。尚未启动服务，也未合入正在使用的应用。")
    print("该包含私有稿件或缓存，未另行加密，仅在受控目录内保存。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, zipfile.BadZipFile, ValueError, KeyError, TypeError, RuntimeError) as exc:
        sys.exit(f"快照未通过，{exc}")
