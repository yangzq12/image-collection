"""下一轮看图。先固定样本，逐张记理由，最后在隔离目录编译。全程不调用模型。"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build
from build import DATA, read, write, require, POSTS

BASE = DATA / "learn/rounds"
BATCH = re.compile(r"b([2-9]|[1-9][0-9]+)")
PIC = re.compile(r"[a-z0-9-]+/[0-9a-f]{16}")
DIRECTIONS = {
    "E5": ("箭头|图标|图示|图解|标签|引线|圈出|框出|连线|虚线|折线|刻度|圆圈|图表|放大窗|"
           "对比框|徽章|分格|示意图|放大镜|线条|色块|图案"),
    "P5": ("字体|字号|字重|字形|笔画|衬线|手写|手绘字|行距|字距|错行|断行|小字|大写|"
           "粗体|花体|数字|分行|斜体"),
}
QUOTAS = (("E5", 16), ("P5", 16), ("开放", 8))
VERSION = "标注与字体-1"


def stable(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normal(text):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text).casefold())


def exclude(data):
    """旧卡全量案例也排除，不能只扣除第二代最终展示的几张图。"""
    seen = set(read(data / "exam/holdout.json")) | set(read(data / "seed/pics-map.json").values())
    for path in sorted((data / "learn").glob("b[0-9]*/map.json")):
        seen.update(read(path).values())
    for card in read(data.parent / "observe/cards.json"):
        seen.update(card["cases"])
    seen.update(read(data / "learn/subjects.json"))
    return seen


def eligible(library, seen):
    # 同源文件即使挪了目录也只用一次。不从 restore_prompt 或考试内容读取任何线索。
    files = {p.split("/")[-1] for p in seen}
    return {p: row for p, row in library.items()
            if PIC.fullmatch(p) and p not in seen and p.split("/")[-1] not in files
            and row.get("core") and row.get("idea") and row.get("keys")}


def clues(row, direction):
    if direction == "开放":
        return []
    text = " ".join([row["idea"], *(r["see"] for r in row["keys"])])
    return sorted(set(re.findall(DIRECTIONS[direction], text)))


def draw(batch, pool):
    """先按线索个数排序，同档固定散列顺序。开放组不以文案里出现的字筛选。"""
    require(bool(BATCH.fullmatch(batch)), "轮次必须从 b2 开始")
    result, used, messages, files = {}, set(), set(), set()
    for direction, count in QUOTAS:
        candidates = []
        for p, row in pool.items():
            if p in used:
                continue
            hints = clues(row, direction)
            if direction == "开放" or hints:
                candidates.append((-len(hints), stable(f"{VERSION}:{batch}:{direction}:{p}"), p))
        take = 0
        for _, _, p in sorted(candidates):
            content = normal(pool[p]["core"])
            key = p.split("/")[-1]
            if key in files or not content or content in messages:
                continue
            files.add(key)
            used.add(p)
            messages.add(content)
            result[f"R{len(result)+1:02}"] = {"pic": p, "purpose": direction}
            take += 1
            if take == count:
                break
        require(take == count, f"{direction} 只选出 {take} 张，先调整下一轮抽样方案")
    return result


def batches(base=BASE):
    if not base.exists():
        return []
    names = [p.name for p in base.iterdir() if p.is_dir() and p.name.startswith("b")]
    require(all(BATCH.fullmatch(k) for k in names), "轮次目录名错误")
    names.sort(key=lambda k: int(k[1:]))
    require(names == [f"b{x}" for x in range(2, len(names)+2)], "轮次不能跳号")
    return names


def plans(data=DATA, base=BASE, *, more=False):
    library = read(data.parent / "observe/library.json")
    seen = exclude(data)
    rounds = {}
    names = batches(base)
    if more:
        names.append("b" + str(len(names)+2))
    for i, k in enumerate(names):
        # b2、b3 已按原始清单看过。后续轮次扣除后来核对出的旧标注和信息图清单。
        if int(k[1:]) >= 4:
            seen.update(read(data / "seed/labels-map.json").values())
            info = data / "learn/info/plan.json"
            if info.exists():
                seen.update(r["pic"] for r in read(info)["selection"].values())
        pool = eligible(library, seen)
        plan = {"strategy": VERSION, "batch": k, "eligible": len(pool), "selection": draw(k, pool)}
        if more and i == len(names)-1:
            path = base / k
            path.mkdir(exist_ok=False, parents=True)
            write(path / "plan.json", plan)
        else:
            require(plan == read(base / k / "plan.json"), k + " 抽样已改变，不能覆盖旧证据")
        rounds[k] = plan
        seen.update(r["pic"] for r in plan["selection"].values())
    return library, rounds


def show(batch, start, limit, *, data=DATA, base=BASE):
    library, rounds = plans(data, base)
    require(batch in rounds, "没有这个轮次")
    for ident, row in list(rounds[batch]["selection"].items())[start-1:start-1+limit]:
        p = row["pic"]
        print(ident, p, library[p]["core"], sep="\t")


def prose(obj, field, source):
    text = obj.get(field)
    require(isinstance(text, str) and text.strip(), f"{source} 缺少 {field}")
    return text.strip()


def reviewed(plan, rows):
    """样本须逐张交回，零要点也要说明舍弃原因。"""
    batch, sample = plan["batch"], plan["selection"]
    indexed = build.keyed(rows, "pic", batch)
    require(set(sample) == set(indexed), f"{batch} 尚未逐张核对，缺 {len(sample.keys()-indexed.keys())}，多 {len(indexed.keys()-sample.keys())}")
    out = []
    for key, selection in sample.items():
        source = f"{batch}-{key}"
        row = indexed[key]
        subject = prose(row, "subject", source)
        cat = prose(row, "cat", source)
        notes = row["points"]
        require(isinstance(notes, list) and len(notes) <= 2, source + " 每张最多保留两个要点")
        if not notes:
            prose(row, "skip", source)
        else:
            require(not row.get("skip"), source + " 保留与放弃不能并存")
        if "gap" in row:
            prose(row, "gap", source)
            prose(row, "gap_why", source)
        unique = set()
        for p in notes:
            role = p["role"]
            require(role in POSTS, source + " 岗位不存在")
            deps = p["depends"]
            require(isinstance(deps, list) and set(deps) <= set(POSTS) - {role} and len(set(deps)) == len(deps),
                    source + " 依赖不合法")
            for k in ("what", "why", "move"):
                prose(p, k, source)
            require(p["what"] not in unique, source + " 同一个点写了两次")
            unique.add(p["what"])
        out.append({**row, "subject": subject, "cat": cat, "image": selection["pic"],
                    "batch": batch, "purpose": selection["purpose"]})
    return out


def gap_report(rows):
    """同一张图只记一次。达标仅建议复核，不在岗位表写入任何内容。"""
    groups = defaultdict(list)
    for row in rows:
        if row.get("gap"):
            groups[row["gap"].strip()].append(row)
    result = []
    for name, matches in sorted(groups.items()):
        pictures = {m["image"] for m in matches}
        categories = {m["cat"] for m in matches}
        batches = {m["batch"] for m in matches}
        if len(pictures) >= 5 and len(categories) >= 3 and len(batches) >= 2:
            result.append({"name": name, "pictures": len(pictures), "categories": sorted(categories),
                           "rounds": sorted(batches),
                           "evidence": [{"pic": m["image"], "why": m["gap_why"]} for m in matches]})
    return result


def validate_methods(specs, points):
    terms = {}
    for m in specs:
        key = m["id"]
        post = m["post"]
        require(post in POSTS and re.fullmatch(post+r"-[a-z][a-z0-9-]*", key), "编号与岗位不符 " + key)
        require(key not in terms, "方法编号重复 " + key)
        for k in build.FIELDS:
            prose(m, k, key)
        require(m["check"].endswith("？"), key + " 的先问需要是可回答的问题")
        require("status" not in m, key + " 不能自行声明上场状态")
        require(isinstance(m["points"], list) and m["points"], key + " 不可无例证")
        for point in m["points"]:
            require(point in points and points[point]["role"] == post, key + " 不能引用其他岗位或旧批次 " + point)
        words = m["terms"]
        require(isinstance(words, list) and words and all(isinstance(w, str) and re.fullmatch(r"\S+", w) for w in words),
                key + " 适用词表不完整")
        terms[key] = tuple(dict.fromkeys(words))
    return terms


def copy_inputs(data, target):
    """不复制密钥、原图、调用缓存、投票或历史。整个编译器只看到临时目录。"""
    needed = ["posts.json", "learn/subjects.json", "learn/methods.json", "exam/holdout.json"]
    needed.extend(p.relative_to(data) for p in (data / "seed").iterdir() if p.suffix in (".json", ".tsv"))
    needed.extend(p.relative_to(data) for p in (data / "learn").glob("b[0-9]*/*.json"))
    for name in needed:
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(data / name, dst)
    (target.parent / "observe").mkdir()
    shutil.copyfile(data.parent / "observe/library.json", target.parent / "observe/library.json")


def digest(data):
    return stable(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


@dataclass
class Preview:
    catalog: dict
    data: dict
    terms: dict

    def network(self):
        from net import Net
        net = Net(self.data)
        require(not net.store.file, "候选网必须使用临时记忆")
        net.conditions.index.update(self.terms)
        return net


def compile_rounds(data=DATA, base=BASE):
    library, rounds = plans(data, base)
    require(rounds, "请先固定一轮样本")
    rows, summary, specs = [], [], read(base / "methods.json")
    old = read(data / "items.json")
    original_links = read(data / "links.json")
    with tempfile.TemporaryDirectory(prefix="think-review-") as home:
        target = Path(home) / "think"
        copy_inputs(data, target)
        subjects = read(target / "learn/subjects.json")
        for name, plan in rounds.items():
            current = reviewed(plan, read(base / name / "review.json"))
            rows.extend(current)
            points = [p for r in current for p in r["points"]]
            summary.append({"batch": name, "pool": plan["eligible"], "count": len(current),
                            "kept": sum(bool(r["points"]) for r in current), "points": len(points),
                            "targets": dict(Counter(r["purpose"] for r in current)),
                            "posts": dict(sorted(Counter(p["role"] for p in points).items()))})
            folder = target / "learn" / name
            write(folder / "map.json", {r["pic"]: r["image"] for r in current})
            write(folder / "points-01.json", current)
            for r in current:
                require(r["image"] not in subjects, "图片被重复登记")
                subjects[r["image"]] = {"subject": r["subject"], "category": r["cat"]}
        write(target / "learn/subjects.json", subjects)
        write(target / "learn/methods.json", read(target / "learn/methods.json") + specs)
        pts, methods, graph = build.prepare(target)

    require(methods[:len(old)] == old, "正式知识发生漂移，请先独立检查基线")
    sources = {p["id"]: p for p in pts if p["id"].split("-")[0] in rounds}
    terms = validate_methods(specs, sources)
    published = []
    for m in methods[len(old):]:
        examples = []
        raw_subjects = set()
        batches_seen = set()
        for point_id, case in zip(m["from"], m["examples"] + m["additional"], strict=True):
            p = sources[point_id]
            examples.append({**case, "ref": point_id, "reason": p["why"], "move": p["move"]})
            raw_subjects.add(normal(case["subject"]))
            batches_seen.add(point_id.split("-")[0])
        require(len(raw_subjects) == m["support"]["subjects"] and "" not in raw_subjects,
                m["id"] + " 主体仅差标点或大小写，请统一命名")
        published.append({"id": m["id"], "post": m["post"], **{k: m[k] for k in build.FIELDS},
                          "status": "待验证" if m["status"] == "在用" else "待补图",
                          "rounds": sorted(batches_seen), "examples": examples,
                          "support": m["support"]})
    # 定向抽样会增加某些岗位的共现，尤其不能把未分析创意的图片当成「直说」战绩。
    # 先隔离方法变量。连接的增量仅供独立复核，不放入本次预览排序。
    edges = {k: v["learn"] - original_links.get(k, {}).get("learn", 0)
             for k, v in graph.items() if v["learn"] > original_links.get(k, {}).get("learn", 0)}
    catalog = {"strategy": VERSION, "source": digest({"samples": rounds, "reviews": rows, "specs": specs}),
               "rounds": summary, "methods": published, "gaps": gap_report(rows),
               "link_observations": {k: v for k, v in edges.items() if not k.startswith("X>")},
               "plain_unverified": sum(v for k, v in edges.items() if k.startswith("X>"))}
    return Preview(catalog, {"posts": read(data/"posts.json"), "items": methods, "links": original_links}, terms)


def inspect(preview, post, text):
    require(post in POSTS, "没有这个岗位")
    net = preview.network()
    try:
        return net.ranking(text, net.of(post))
    finally:
        net.store.close()


def probes(p, path=BASE / "probes.tsv"):
    """人工编写的检索例题。仅比较已经指定岗位之后的短名单，不推算成稿质量。"""
    from net import Net
    base, expanded, guided = Net.isolated(), Net(p.data), p.network()
    rows, seen = [], set()

    def lookup(net, post, brief):
        return [v["id"] for v in net.ranking(brief, net.of(post))]

    try:
        require(all(not n.store.file for n in (base, expanded, guided)), "不能读取使用反馈")
        for line in path.read_text().splitlines():
            code, goal, brief = line.split("\t")
            require(code and code not in seen and brief.strip(), "重复或空白检索题")
            seen.add(code)
            require(goal in guided.items and guided.status(goal) == "在用", "预期项未到试用条件 " + goal)
            post = guided.items[goal]["post"]
            rows.append({"code": code, "goal": goal, "brief": brief, "post": post,
                         "new": goal in p.terms, "base": lookup(base, post, brief),
                         "text": lookup(expanded, post, brief), "extra": lookup(guided, post, brief)})
    finally:
        for n in (base, expanded, guided):
            n.store.close()
    return rows


def probe_summary(rows):
    result = []
    for group, yes in (("新方法", True), ("旧方法", False)):
        samples = [v for v in rows if v["new"] == yes]
        if not samples:
            continue
        for key, label in (("base", "原版"), ("text", "只加方法"), ("extra", "带适用词")):
            if yes and key == "base":
                continue
            first = sum(v["goal"] == v[key][0] for v in samples)
            second = sum(v["goal"] in v[key][:2] for v in samples)
            misses = [v["code"] for v in samples if v["goal"] not in v[key][:2]]
            result.append({"group": group, "version": label, "n": len(samples), "first": first,
                           "top_two": second, "miss": misses})
    return result


def report(preview, path=BASE / "probes.tsv"):
    rows = probes(preview, path)
    return {**preview.catalog, "tests": {"rows": rows, "summary": probe_summary(rows)}}


def summary(p):
    report = p.catalog
    for r in report["rounds"]:
        print(f"{r['batch']}　可选 {r['pool']}，看图 {r['count']}，取点图 {r['kept']}，"
              f"不取 {r['count']-r['kept']}，要点 {r['points']}")
    methods = report["methods"]
    counts = Counter(m["status"] for m in methods)
    both = sum(len(m["rounds"]) > 1 for m in methods)
    print(f"方法提案 {len(methods)}，待验证 {counts['待验证']}，跨轮 {both}，待补图 {counts['待补图']}")
    print(f"新增岗位提议 {len(report['gaps'])}，新观察到的连接类型 {len(report['link_observations'])}，"
          f"未单独确认的直说关联 {report['plain_unverified']}。正式网络未写入。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("next", help="固定下一轮，只新增 plan.json")
    show_parser = sub.add_parser("show", help="查看本轮图号及原图主张")
    show_parser.add_argument("batch")
    show_parser.add_argument("--start", type=int, default=1)
    show_parser.add_argument("--limit", type=int, default=40)
    sub.add_parser("check", help="核对已发布的复核材料")
    sub.add_parser("probe", help="核对已登记的岗位内检索题")
    sub.add_parser("preview", help="临时编译，列出方法和证据")
    sub.add_parser("catalog", help="更新网页可查的提案目录，不启用任何方法")
    order = sub.add_parser("rank", help="在无历史的临时网络内对一个岗位的知识排序")
    order.add_argument("post", choices=POSTS)
    order.add_argument("query")
    args = parser.parse_args()
    if args.action == "next":
        for name in batches():
            path = BASE / name
            reviewed(read(path / "plan.json"), read(path / "review.json"))
        _, all_plans = plans(more=True)
        name = next(reversed(all_plans))
        print(f"已固定 {name}，{len(all_plans[name]['selection'])} 张。请按图号记录复核结果。")
        return
    if args.action == "show":
        require(args.start > 0 and args.limit > 0, "起始位置与条数要大于零")
        show(args.batch, args.start, args.limit)
        return
    result = compile_rounds()
    summary(result)
    if args.action == "probe":
        rows = probes(result)
        for v in probe_summary(rows):
            print(v["group"], v["version"], "题数", v["n"], "首位", v["first"],
                  "前二", v["top_two"], "前二未命中", "、".join(v["miss"]) or "无")
        for r in rows:
            if r["goal"] != r["extra"][0]:
                print(r["code"], "预期", r["goal"], "实际前二", "、".join(r["extra"][:2]))
    elif args.action == "preview":
        for m in result.catalog["methods"]:
            print(m["id"], m["name"], m["support"]["subjects"], "个主体", "、".join(m["rounds"]), m["status"])
    elif args.action == "catalog":
        write(BASE / "catalog.json", report(result))
    elif args.action == "check":
        require(report(result) == read(BASE / "catalog.json"), "已展示的提案有变化，请核对后执行 catalog")
        print("网页复核记录与隔离编译一致", result.catalog["source"])
    else:
        names = {m["id"]: m["name"] for m in result.data["items"]}
        for r in inspect(result, args.post, args.query):
            print(r["id"], names[r["id"]], r["score"], " / ".join(r["matches"]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError) as exc:
        sys.exit(f"学习材料校验未完成，{exc}")
