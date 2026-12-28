"""备份或校验本站私有数据。恢复只写入全新目录，不覆盖现有资料。"""

import argparse
import fcntl
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "think"))
from showcase_files import SHOWCASES  # noqa: E402

DB = "data/think/platform.sqlite3"
LEDGER = "data/think/calls.jsonl"
TEXT = {"data/observe/restore-prompts.json", "data/pictures.json", "data/marks.json"}
MEDIA = re.compile(
    r"(?:(?:images|thumbs)/[0-9a-f]{8,64}|data/observe/thumbs/[a-z][a-z-]*/[0-9a-f]{8,64}"
    r"|library/[a-z][a-z-]*/[0-9a-f]{2}/[0-9a-f]{8,64})\.jpg"
)
LOCAL = re.compile(r"data/(?:think/cache/[0-9a-f]{64}\.json|collection/[0-9a-f]{64}(?:\.small)?\.webp)")
EXAMPLE = {"data/think/showcase/" + k for files in SHOWCASES.values() for k in files}
# 仅恢复旧快照时识别这些文件。旧示例整组转存到私有目录，绝不自动对外提供旧的输入包。
EARLIER_EXAMPLES = {
    "data/think/showcase/" + k
    for k in (
        "book-2.zip",
        "case-2.zip",
        "case-revision.zip",
        "price-poster.zip",
        "price-revision.zip",
        "price-texture.webp",
        *(
            f"{base}{ext}"
            for base in ("poster", "revision", "book", "price", "price-edit")
            for ext in (".webp", ".png", "-sent.webp")
        ),
    )
}
MANIFEST = "manifest.json"


def allowed(name):
    return (
        name in TEXT | EXAMPLE | EARLIER_EXAMPLES | {DB, LEDGER}
        or LOCAL.fullmatch(name)
        or MEDIA.fullmatch(name)
    )


def uploads(db):
    if (
        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("数据库校验未通过")
    if db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','running','stopping')").fetchone():
        raise ValueError("请等进行中的写作结束后备份")
    if db.execute(
        "SELECT name FROM sqlite_master WHERE name='illustrations' AND type='table'"
    ).fetchone():
        if db.execute(
            "SELECT 1 FROM illustrations WHERE state IN ('queued','running','stopping')"
        ).fetchone():
            raise ValueError("请等待生图任务结束后备份")
    for (key,) in db.execute("SELECT id FROM uploads"):
        if not re.fullmatch(r"upload/[0-9a-f]{64}", key):
            raise ValueError("上传记录不完整")
        for ext in (".webp", ".small.webp"):
            yield "data/collection/" + key.split("/")[1] + ext


def media(root):
    for key in json.loads((root / "data/observe/library.json").read_text()):
        source, code = key.split("/")
        yield "data/observe/thumbs/" + key + ".jpg"
        yield f"library/{source}/{code[:2]}/{code}.jpg"
    extra = root / "data/pictures.json"
    if extra.is_file():
        for item in json.loads(extra.read_text()):
            for folder in ("thumbs/", "images/"):
                yield folder + item["id"] + ".jpg"


def private_path(root, name):
    if not allowed(name):
        raise ValueError("有未识别的文件")
    path = root / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("缺少文件或含符号链接　" + name)
    return path


def create(root=ROOT, *, include_media=False, directory=None):
    root = root.resolve()
    dest = directory or root / "data/think/private"
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = "platform-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4) + ".zip"
    archive = dest / name
    files = {}
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        # SQLite 的在线备份同时包含已经提交到 WAL 的记录。
        with (
            closing(sqlite3.connect(private_path(root, DB).as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(work / "db")) as db,
        ):
            src.backup(db)
            local = list(uploads(db))
        files[DB] = work / "db"
        if (root / LEDGER).exists():
            with (root / LEDGER).with_suffix(".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                files[LEDGER] = work / "ledger"
                files[LEDGER].write_bytes(private_path(root, LEDGER).read_bytes())
        keys = [k for k in TEXT if (root / k).is_file()] + local
        keys.extend(str(p.relative_to(root)) for p in (root / "data/think/cache").glob("*.json"))
        keys.extend(k for k in EXAMPLE if (root / k).is_file())
        if include_media:
            keys.extend(media(root))
        for key in keys:
            files[key] = private_path(root, key)
        table = {}
        out = work / "snapshot.zip"
        with ZipFile(out, "x") as z:
            for key, path in sorted(files.items()):
                raw = path.read_bytes()
                table[key] = sha256(raw).hexdigest()
                z.writestr(
                    key,
                    raw,
                    compress_type=ZIP_STORED if key.endswith((".jpg", ".webp")) else ZIP_DEFLATED,
                )
            z.writestr(MANIFEST, json.dumps(table, sort_keys=True), compress_type=ZIP_DEFLATED)
        out.chmod(0o600)
        verify(out)
        os.link(out, archive)
    return archive


def verify(archive, *, restore=None):
    """检查名单、逐项摘要和数据库。校验完成后才使恢复目录可见。"""
    if restore is not None and (restore.exists() or restore.is_symlink()):
        raise ValueError("恢复目录必须尚不存在")
    with (
        tempfile.TemporaryDirectory(dir=restore.parent if restore else None) as tmp,
        ZipFile(archive) as z,
    ):
        base = Path(tmp) / "copy"
        base.mkdir(mode=0o700)
        names = z.namelist()
        if len(set(names)) != len(names) or names.count(MANIFEST) != 1:
            raise ValueError("快照清单缺失或存在重复文件")
        table = json.loads(z.read(MANIFEST))
        if not isinstance(table, dict) or set(names) != (set(table) | {MANIFEST}) or DB not in table:
            raise ValueError("快照清单不完整")
        for name, digest in table.items():
            if not allowed(name):
                raise ValueError("快照中含有范围外的路径")
            content = z.read(name)
            if sha256(content).hexdigest() != digest:
                raise ValueError("文件与备份记录不一致　" + name)
            if restore is not None or name == DB:
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with path.open("xb") as target:
                    target.write(content)
                path.chmod(0o600)
        with closing(sqlite3.connect((base / DB).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            if set(uploads(db)) - table.keys():
                raise ValueError("快照不含完整的上传图片")
        if restore is not None:
            if EARLIER_EXAMPLES.intersection(table):
                archived = base / "data/think/private/showcase"
                archived.parent.mkdir(mode=0o700)
                (base / "data/think/showcase").rename(archived)
            base.rename(restore)
        return len(table)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="cmd", required=True)
    backup = cmd.add_parser("create")
    backup.add_argument("--media", action="store_true", help="另外打包图库实际使用的本机原图与缩略图")
    backup.add_argument("--directory", type=Path)
    cmd.add_parser("check").add_argument("file", type=Path)
    restore = cmd.add_parser("restore")
    restore.add_argument("file", type=Path)
    restore.add_argument("target", type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "create":
            path = create(include_media=args.media, directory=args.directory)
            print("已完成备份并校验", path)
            print("包含私有记录，未加密。模型配置请另行保管。")
        else:
            target = args.target if args.cmd == "restore" else None
            count = verify(args.file, restore=target)
            print("已恢复并校验" if target else "已校验", count, "个文件", target or args.file)
    except (OSError, ValueError, KeyError, sqlite3.DatabaseError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
