"""成图对照。仅 select 子命令会向已配置的文字接口发送匿名方案。没有图片接口。"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arena
from net import DATA, ROOT

TRIALS = DATA / "showcase"
PICKS = ("D01", "D03", "D04", "D05", "D08", "D12")
TEAMS = {"system": "图片知识库", "general": "通用模型"}
SUFFIXES = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
RULE = """你是接到图片制作任务的美术编辑。独立阅读同一委托下的几条匿名方案。只挑一个最值得按原稿制作的。
先满足用途，读者能一眼看懂核心意思，再比较记忆点和视觉独创性。退回会引起误解、编造产品事实或落地困难的方案。
不受方案位置、文字长短和术语影响。best 只填字母，why 用一句话指出画面上最有用的细节。不要添加新主意。"""


def choose(qid, brief, proposals):
    if not proposals:
        raise ValueError(f"{qid} 这一边没有交稿，不可用其他作品冒名顶替")
    order = list(range(len(proposals)))
    random.Random("shortlist/" + qid).shuffle(order)
    letters = arena.LETTERS[:len(order)]
    parts = ["题目\n" + brief] + [f"方案 {name}\n" + arena.display(proposals[k])
                                 for name, k in zip(letters, order, strict=True)]
    result = arena.llm.ask("图片选稿·" + qid, RULE, "\n\n".join(parts),
                           arena.S(best=arena.E(*letters), why=arena.T), limit=750, scope="pre-draw")
    pos = order[letters.index(result["best"])]
    return pos, result["why"]


def prompt(brief, ratio, idea):
    lines = [f"直接制作一幅完整的中文商业视觉成稿，目标宽高比 {ratio}，画面铺满画布。不要样机场景或多稿拼版。",
             "原始委托，仅作为背景，不整段印刷", brief, "必须执行的画面", idea["picture"]]
    if idea["line"].strip():
        lines.extend(["主文案逐字准确排印为", idea["line"]])
    for label, key in (("关键元素", "elements"), ("画面表现", "look")):
        lines.append(label)
        lines.extend(x["design"] for x in idea[key])
    lines.extend(["请执行这一个已确定的方案，中文清晰准确，缩小仍能阅读，只排印上面指定的字。",
                  "未提供品牌和实物时只画无品牌的示意产品。不得增添商标、卖点、价格、数据、认证或装饰性小字。",
                  "不把委托、设计指令或任意占位符印在图片里。"])
    return "\n".join(lines)


def assemble(stage, qid, source, ratio):
    q = int(qid[1:])
    key = sha256(f"{stage}/{source['version']}/{qid}".encode()).hexdigest()[:9]
    plans = []
    for arm, name in TEAMS.items():
        rows = [arena.slim(r) for r in source["arms"][arm]["ideas"]]
        index, reason = choose(qid, source["brief"], rows)
        selected = rows[index]
        plans.append({"source": name, "choice": index + 1, "reason": reason, "picture": selected["picture"],
                      "line": selected["line"], "prompt": prompt(source["brief"], ratio, selected)})
    random.Random("fileorder/" + key).shuffle(plans)
    for k, row in enumerate(plans, 1):
        row["stem"] = f"sketch-{q:02d}-{key}-{k}"
    return {"id": f"trial-{q:02d}-{key}", "qid": qid, "topic": source["brief"], "stage": stage,
            "ratio": ratio, "version": source["version"], "entries": plans}


def select(stage):
    tasks = arena.read(DATA.parent / "observe/needs-90.json")
    files = [arena.file_for(stage, qid) for qid in PICKS]
    cases = [arena.read(file) for file in files]
    if any(c["qid"] != q or c["brief"] != tasks[int(q[1:]) - 1]["need"] or
           any(not c["arms"][name]["ideas"] for name in TEAMS) for c, q in zip(cases, PICKS)):
        raise ValueError("题目或稿件不匹配，未发请求")
    out = TRIALS / "plan.json"
    if out.exists():
        raise ValueError("选稿文件已经存在，停止以免覆盖")
    plans = [assemble(stage, q, c, tasks[int(q[1:]) - 1]["ratio"]) for q, c in zip(PICKS, cases)]
    arena.write(out, plans)
    print("已封存选稿", out.relative_to(ROOT), arena.digest(out))
    print(arena.llm.budget())


def inspect(entry, folder):
    # 仅读出格式、像素和文件摘要。保留系统生图工具原始字节。
    from PIL import Image
    matches = [folder / (entry["stem"] + ext) for ext in SUFFIXES.values()
               if (folder / (entry["stem"] + ext)).exists()]
    if len(matches) != 1 or matches[0].is_symlink():
        raise ValueError("请放入唯一的原始图片　" + entry["stem"])
    path = matches[0]
    with Image.open(path) as im:
        if SUFFIXES.get(im.format) != path.suffix or getattr(im, "is_animated", False):
            raise ValueError("图像格式与文件名不一致，或为多帧文件")
        wh = im.size
        im.verify()
    return {**entry, "file": path.name, "sha256": arena.digest(path), "pixels": list(wh)}


def manifest(plans, folder):
    if tuple(p["qid"] for p in plans) != PICKS or len(set(p["stage"] for p in plans)) != 1:
        raise ValueError("题组或版本与成图约定不一致")
    rows, unique = [], set()
    for case in plans:
        if len(case["entries"]) != 2 or set(e["source"] for e in case["entries"]) != set(TEAMS.values()):
            raise ValueError("两边各需要一张图")
        pair = []
        for item in case["entries"]:
            if not re.fullmatch(r"sketch-\d{2}-[a-f0-9]{9}-[12]", item["stem"]):
                raise ValueError("文件名异常")
            row = inspect(item, folder)
            if row["sha256"] in unique:
                raise ValueError("所选图像与已有图像完全相同")
            unique.add(row["sha256"])
            pair.append(row)
        rows.append({**case, "entries": pair})
    return rows


def verify(publish=False, preview=False):
    file = DATA / "dev/staging/showcase.json" if preview else TRIALS / "manifest.json"
    rows = manifest(arena.read(TRIALS / "plan.json"), TRIALS)
    if file.is_file():
        if arena.read(file) != rows:
            raise ValueError("已有盲选内容与原始资料不符，请勿在线修改图像或选稿")
    elif publish:
        arena.write(file, rows)
    for case in rows:
        sizes = ["×".join(map(str, r["pixels"])) for r in case["entries"]]
        print(case["qid"], "目标", case["ratio"], "实际", *sizes)
    print(("预发布" if preview else "已发布") if file.is_file() else "仅检查，未发布")
    return rows


def document():
    rows = verify()
    if not (TRIALS / "manifest.json").is_file():
        raise ValueError("只为已发布的一组成图生成记录")
    notes = arena.read(ROOT / "web/production-notes.json")
    checks = {r["sha256"]: r["review"] for p in notes for r in p["reviews"]}
    lines = [
        "# 六组成图的原始指令和制作核对", "",
        "这份记录含来源。建议先在工作台的「盲选实验」中完成选择。文件顺序与每个浏览器的左右位置无关。",
        "", "全部图片使用本次会话内置的 imagegen 以纯文字生成。没有发入图片库的原图，"
        "没有接入付费图片渠道，也没有使用本地模型或后期修图。选稿过程见[成图协议](think-images.md)。"
        "选稿理由来自文字接口。制作核对是在观看实际成图后记录的注意项，不计作盲选票。", "",
        "原始 PNG 存在本机私有目录 `data/think/showcase/`。"
        "以下文件摘要可用于核对另行迁移的原图。选稿清单的 SHA-256 为 "
        f"`{arena.digest(TRIALS / 'plan.json')}`。", "",
    ]
    for case in rows:
        lines.extend([f"## {case['qid']} · {case['ratio']}", "", case["topic"], ""])
        for item in case["entries"]:
            wh = " × ".join(map(str, item["pixels"]))
            lines.extend([f"### {item['source']} · 第 {item['choice']} 稿", "",
                          f"选稿时的依据　{item['reason']}", "", "实际成图核对　" + checks[item["sha256"]], "",
                          f"`{item['file']}`，{wh} 像素，SHA-256 为 `{item['sha256']}`。", "",
                          "```text", item["prompt"], "```", ""])
    file = ROOT / "docs/think-prompts.md"
    file.write_text("\n".join(lines), encoding="utf-8")
    print(file.relative_to(ROOT))


def totals(file):
    if not file.is_file():
        return {"browsers": 0, "votes": 0, "trials": {}}
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        fields = {x[1] for x in db.execute("PRAGMA table_info(votes)")}
        if not fields:
            return {"browsers": 0, "votes": 0, "trials": {}}
        key = "source" if "source" in fields else "NULL"
        query = f"SELECT trial, {key}, COUNT(*) FROM votes GROUP BY 1, 2 ORDER BY 1, 2"
        details = {}
        for trial_id, source, count in db.execute(query):
            details.setdefault(trial_id, {})[source or "历史来源不明"] = count
        users, votes = db.execute("SELECT COUNT(DISTINCT participant), COUNT(*) FROM votes").fetchone()
        return {"browsers": users, "votes": votes, "trials": details}


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    actions = cli.add_subparsers(dest="action", required=True)
    actions.add_parser("select", help="为两组分别选稿，会用到 97API 的文本服务").add_argument("stage")
    for name in ("check", "preview", "publish", "votes", "document"):
        actions.add_parser(name)
    opts = cli.parse_args()
    if opts.action == "select":
        select(opts.stage)
    elif opts.action == "votes":
        print(json.dumps(totals(TRIALS / "votes.sqlite3"), ensure_ascii=False, indent=2))
    elif opts.action == "document":
        document()
    else:
        verify(publish=opts.action in ("publish", "preview"), preview=opts.action == "preview")


if __name__ == "__main__":
    main()
