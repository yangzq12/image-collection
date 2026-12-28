"""按独立仓库中的只读清单迁移图例和盲选成图。原始字节保持不变，运行资料另行保存。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "docs/media-index.json"
SHOW = "data/think/showcase/"
SCOPES = ("methods", "library", "showcase", "web", "legacy", "all")
PIC = re.compile("[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]{2,}")
ART = re.compile(r"sketch-\d{2}-[a-f0-9]{9}-[12]\.png")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(ok, text):
    if not ok:
        raise ValueError(text)


def path_at(root, relative):
    """路径来自 Git 清单。不接受归档自行指定的文件名、上级路径或软链接。"""
    require(isinstance(relative, str) and re.fullmatch("[A-Za-z0-9_./-]+", relative)
            and not any(s in ("", ".", "..") for s in relative.split("/")), "清单中存在异常路径")
    path = root.resolve() / relative
    require(path.resolve() == path, "不能使用链接路径 " + relative)
    return path


def digest(b):
    return hashlib.sha256(b).hexdigest()


def catalog(root=ROOT):
    ids = set(load(root / "data/observe/library.json"))
    methods = load(root / "data/think/items.json")
    used = {e["pic"] for m in methods for k in ("examples", "additional") for e in m.get(k, [])}
    require(used <= ids, "观察库缺少在用方法的案例")
    out = {}
    for pic in sorted(ids):
        require(PIC.fullmatch(pic), "观察编号异常")
        src, key = pic.split("/")
        group = "methods" if pic in used else "library"
        out[f"library/{src}/{key[:2]}/{key}.jpg"] = group
        out[f"data/observe/thumbs/{src}/{key}.jpg"] = group
    return out


def notes(root=ROOT):
    reviews = load(root / "web/production-notes.json")
    return {v["sha256"] for row in reviews for v in row["reviews"]}


def web_media(root=ROOT):
    """从文字制作记录和匿名票获取网页所需的七张示范图与九十八张对照图。"""
    folder = root / "web/examples"
    art = load(folder / "return.json")["art"] + load(folder / "umbrella-art.json") + load(folder / "trial-art.json")
    out = {}
    for row in art:
        path = row["path"]
        require(re.fullmatch(r"/think/examples/[a-z-]+\.png", path), "示范图路径异常")
        out["web/" + path.removeprefix("/think/")] = row["sha256"]
    require(len(out) == len(art) == 7, "示范图数量异常")
    votes = load(root / "docs/image-study/votes.json")
    for item in votes["comparison"] + votes["revision"]:
        for label, row in item["rows"].items():
            name = f'{item["qid"]}-{label}.jpg'
            require(re.fullmatch(r"(?:F\d{2}-[A-F]|p\d{2}-[AB])\.jpg", name), "对照图路径异常")
            out["web/study-assets/" + name] = row["hash"]
    require(len(out) == len(set(out.values())) == 105, "网页配图缺失或重复")
    return out


def paths(root=ROOT):
    out = catalog(root)
    out.update(dict.fromkeys(web_media(root), "web"))
    for name in ("manifest.json", "plan.json"):
        out[SHOW + name] = "showcase"
    manifest = load(root / SHOW / "manifest.json")
    hashes = {}
    for pair in manifest:
        for step in pair["entries"]:
            name = step["file"]
            require(ART.fullmatch(name) and name not in hashes, "盲选文件名异常")
            hashes[name] = step["sha256"]
            out[SHOW + name] = "showcase"
            require(digest(path_at(root, SHOW+name).read_bytes()) == step["sha256"], "成图与盲选清单不一致")
    require(len(hashes) == 12 and set(hashes.values()) == notes(root), "成图与发布记录不一致")
    return out


def create_index(root=ROOT, target=INDEX):
    rows = {}
    for rel, group in sorted(paths(root).items()):
        data = path_at(root, rel).read_bytes()
        require(bool(data), "空文件 " + rel)
        rows[rel] = [group, len(data), digest(data)]
    body = "{\n" + ",\n".join(" " + json.dumps(k) + ": " + json.dumps(v) for k, v in rows.items()) + "\n}\n"
    if target.exists():
        require(target.read_text() == body, "现有清单和资料不一致，请先复核，未覆盖")
    else:
        with target.open("x") as f:
            f.write(body)
    return rows


def checked_index(root=ROOT, source=INDEX):
    rows = load(source)
    expected = catalog(root)
    web = web_media(root)
    hashes = set()
    for rel, (group, size, sha) in rows.items():
        require(type(size) is int and 0 < size < 64 << 20 and re.fullmatch("[0-9a-f]{64}", sha), "无效媒体记录")
        if group == "web":
            require(web.get(rel) == sha, "配图与文字记录不符 " + rel)
        elif group == "showcase":
            name = rel.removeprefix(SHOW)
            require(rel.startswith(SHOW) and (ART.fullmatch(name) or name in ("plan.json", "manifest.json")),
                    "异常盲选文件名")
            if ART.fullmatch(name):
                hashes.add(sha)
        else:
            require(expected.get(rel) == group, "媒体类型不符 " + rel)
    require(set(expected) <= rows.keys(), "图例清单不完整")
    require(set(web) <= rows.keys(), "网页配图清单不完整")
    require(len(rows) == len(expected) + len(web) + 14 and len(hashes) == 12 and hashes == notes(root), "盲选图片清单不完整")
    require({SHOW + "plan.json", SHOW + "manifest.json"} <= rows.keys(), "盲选资料不完整")
    return rows


def select(rows, scope):
    require(scope in SCOPES, "请选择有效的媒体包")
    return {k: v for k, v in rows.items() if scope == "all" or v[0] == scope
            or (scope == "library" and v[0] == "methods") or (scope == "legacy" and v[0] != "web")}


def exact(data, spec):
    return len(data) == spec[1] and digest(data) == spec[2]


def scan(root, rows):
    missing, different = [], []
    for name, spec in rows.items():
        path = path_at(root, name)
        if not path.is_file():
            missing.append(name)
        elif not exact(path.read_bytes(), spec):
            different.append(name)
    return {"files": len(rows), "bytes": sum(s[1] for s in rows.values()),
            "missing": len(missing), "changed": len(different), "examples": (missing + different)[:5]}


def private(path):
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb")


def pack(root, rows, archive):
    require(not archive.exists() and not archive.is_symlink(), "目标媒体包已存在")
    archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = archive.parent / ("media-" + secrets.token_hex(10) + ".part")
    with private(part) as out, zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for name, spec in sorted(rows.items()):
            data = path_at(root, name).read_bytes()
            require(exact(data, spec), "待打包文件已改变 " + name)
            z.writestr(zipfile.ZipInfo(name), data)
    transfer(part, rows)
    os.link(part, archive)
    part.unlink()


def transfer(archive, rows, dest=None):
    """全包校验和目标冲突检查均通过后，才逐个补入缺失文件。已存在的文件绝不覆盖。"""
    needed = []
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        require(len(infos) == len(rows) and set(z.namelist()) == set(rows), "包内文件与指定范围不符")
        for entry in infos:
            name = entry.filename
            spec = rows[name]
            require(entry.compress_type == zipfile.ZIP_STORED and entry.file_size == spec[1]
                    and entry.compress_size == spec[1] and exact(z.read(entry), spec), "媒体摘要不符 " + name)
            if dest is not None:
                path = path_at(dest, name)
                if path.exists():
                    require(path.is_file() and exact(path.read_bytes(), spec), "目标已有不同内容 " + name)
                else:
                    needed.append(name)
        # 显示清单最后就位，网页不会提前列出仍在复制的作品。
        for name in sorted(needed, key=lambda x: x == SHOW + "manifest.json"):
            path = path_at(dest, name)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            part = path.with_suffix("." + secrets.token_hex(8) + ".part")
            data = z.read(name)
            require(exact(data, rows[name]), "写入前媒体内容改变 " + name)
            with private(part) as f:
                f.write(data)
            os.link(part, path)
            part.unlink()
        return len(needed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    for name in ("scan", "pack", "check", "restore"):
        p = sub.add_parser(name)
        p.add_argument("scope", choices=SCOPES)
        if name != "scan":
            p.add_argument("archive", type=Path)
        if name == "restore":
            p.add_argument("--to", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        if args.cmd == "index":
            print("登记文件", len(create_index()))
            return
        rows = select(checked_index(), args.scope)
        if args.cmd == "scan":
            result = scan(ROOT, rows)
            print(json.dumps(result, ensure_ascii=False))
            if result["missing"] or result["changed"]:
                sys.exit(1)
            return
        if args.cmd == "pack":
            pack(ROOT, rows, args.archive)
        else:
            copied = transfer(args.archive, rows, args.to if args.cmd == "restore" else None)
            if args.cmd == "restore":
                print("补入文件", copied)
        print(f"{args.scope} 已核验 {len(rows)} 个文件，{sum(v[1] for v in rows.values())/1048576:.1f} MiB")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
