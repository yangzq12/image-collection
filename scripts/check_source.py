"""在推送前检查 Git 暂存区与已有分支的历史。只读 Git 对象，避免把本机媒体或凭据打包。"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = {".py", ".md", ".sh", ".tsv", ".txt", ".jsonl", ".json", ".html", ".js", ".cjs", ".css"}
EXACT = {".gitignore", ".gitattributes", ".env.example"}
KNOWLEDGE = {
    "data/observe/library.json",
    *("data/think/" + k + ".json" for k in ("posts", "items", "links", "references", "featured")),
}
PRIVATE = (
    "images/",
    "thumbs/",
    "library/",
    "datasets/",
    "web/study-assets/",
    "docs/think-research/",
    "data/collection/",
    "data/think/dev/",
    "data/marks.json",
    "data/think/private/",
    "data/think/cache/",
    "data/think/showcase/",
    "data/think/delivery/",
    "data/observe/restore-prompts.json",
    "data/password.txt",
    "data/think/calls.jsonl",
    "data/pictures.json",
    "data/picks.tsv",
    "data/shards.txt",
    "data/old-docs/",
)
ENCODED = re.compile(rb"(?:data:image/[^,]{1,50};base64,[a-z0-9+/]{16}|[a-z0-9+/]{512,})", re.I)
SECRET = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-|hf_)[\w-]{18,}"
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def verify(name, raw):
    path = Path(name)
    if (
        (path.suffix.lower() not in SOURCE and name not in EXACT)
        or name.startswith(PRIVATE)
        or (path.name.startswith(".env") and name != ".env.example")
        or path.name == "password.txt"
        or "node_modules" in path.parts
    ):
        raise ValueError("请检查文件是否应当仅存本机")
    if b"\x00" in raw or ENCODED.search(raw) or raw.startswith(b"version https://git-lfs.github.com/"):
        raise ValueError("检测到二进制内容、嵌入数据或 LFS 引用")
    text = raw.decode("utf-8")
    if SECRET.search(raw) or re.search(
        r"(?im)^[ \t]*(?:export[ \t]+)?API97_(?:IMAGE|EXPERT)_KEY[ \t]*=[ \t]*\S", text
    ):
        raise ValueError("可能包含凭据")
    if name == "data/observe/library.json" and any(
        "restore_prompt" in v for v in json.loads(text).values()
    ):
        raise ValueError("观察条目带有本机还原提示词")


def main():
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT:
        raise SystemExit("请在独立仓库中运行")
    revisions = git("rev-list", "--all").decode().splitlines()
    seen = set()
    for revision in [None, *revisions]:
        rows = git("ls-files", "--stage", "-z") if revision is None else git("ls-tree", "-rz", revision)
        for entry in rows.split(b"\0"):
            if not entry:
                continue
            fields, raw_name = entry.split(b"\t", 1)
            mode, kind, stage = fields.decode().split()
            sha = kind if revision is None else stage
            name = raw_name.decode()
            if mode not in ("100644", "100755") or (revision is None and stage != "0"):
                raise SystemExit("非普通文件或有合并冲突　" + name)
            if revision is None and name.startswith("data/") and name not in KNOWLEDGE:
                raise SystemExit("暂存区含有非知识数据　" + name)
            if (sha, name) in seen:
                continue
            try:
                verify(name, git("cat-file", "blob", sha))
            except ValueError as exc:
                raise SystemExit(f"{revision or '暂存区'}　{name}　{exc}") from None
            seen.add((sha, name))
    print(
        f"已检查暂存区和 {len(revisions)} 次提交中的 {len(seen)} 份文件版本，未发现图片、还原词或已知凭据格式。"
    )


if __name__ == "__main__":
    main()
