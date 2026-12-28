"""查看已存的匿名对照结果与偏差。不会请求渠道，也不会生成新答案。"""
import argparse
from collections import Counter
from math import comb
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).parent))
from arena import OUT, read, display, slim, write, GROUPS


def rows(stage, group=None):
    keys = GROUPS.get(group, group.split(",") if group else [])
    return [read(f) for f in sorted((OUT / stage).glob("*.json")) if not keys or f.stem in keys]


def describe(data, arm="general"):
    usable = [r for r in data if arm in r["comparisons"]]
    ideas = [i for r in usable for i in r["arms"]["system"]["ideas"]]
    arm_ideas = [i for r in usable for i in r["arms"][arm]["ideas"]]
    lengths = [list(map(lambda i: len(display(slim(i))), side)) for side in (ideas, arm_ideas)]
    counts = Counter(i["创意"]["岗位"].split()[0] for i in ideas)
    methods = Counter(i["创意"]["知识编号"] or "未引用" for i in ideas)
    out = {
        "n": len(usable), "left": len(ideas), "right": len(arm_ideas),
        "length": [round(statistics.mean(q), 1) if q else 0 for q in lengths],
        "posts": dict(counts), "creative_methods": len(methods) - int("未引用" in methods),
        "no_method": methods.get("未引用", 0) - counts.get("X", 0),
        "used": len({m for r in usable for p in r["arms"]["system"]["trail"] for m in p["used_items"]}),
        "dropped": sum(len(r["arms"]["system"]["dropped"]) for r in usable),
    }
    if arm == "again":
        tests = [r["comparisons"][arm] for r in usable]
        out["pictures"] = {r["qid"]: r["comparisons"][arm]["count"] for r in usable}
        out["delivered"] = {r["qid"]: r["comparisons"][arm]["size"] for r in usable}
        out["passed"] = sum(t["count"] >= 5 and t["size"] == 6 for t in tests)
        return out
    votes = [v for r in usable for v in r["comparisons"][arm]["votes"] if v.get("best")]
    wins = [r["qid"] for r in usable if r["comparisons"][arm]["winner"] == 0]
    split = [r["qid"] for r in usable if len({v["team"] for v in r["comparisons"][arm]["votes"]}) == 2]
    ties = [r["qid"] for r in usable if len(r["arms"]["system"]["ideas"]) == len(r["arms"][arm]["ideas"]) == 3]
    best_post = Counter()
    best_method = Counter()
    for r in usable:
        for v in r["comparisons"][arm]["votes"]:
            if v["team"] == 0 and "index" in v:
                intro = r["arms"]["system"]["ideas"][v["index"]]["创意"]
                best_post[intro["岗位"].split()[0]] += 1
                best_method[intro["知识编号"] or "未引用"] += 1
    n = len(usable)
    out.update(wins=len(wins), won=wins, lost=[r["qid"] for r in usable if r["qid"] not in wins], split=split,
               votes=sum(v["team"] == 0 for v in votes), cast=len(votes), defaults=3*n-len(votes),
               judges=[sum(v["team"] == 0 for r in usable
                           if (v := r["comparisons"][arm]["votes"][j]).get("best")) for j in range(3)],
               full=[sum(q in wins for q in ties), len(ties)],
               positions=dict(Counter(v["best"] for v in votes if v.get("best"))),
               best_post=dict(best_post), best_method=dict(best_method),
               tail=round(sum(comb(n, k) for k in range(len(wins), n + 1)) / 2**n, 6) if n else None)
    return out


def compare_rounds(first, second, arm="general"):
    def decisions(rows):
        return {r["qid"]: r["comparisons"][arm]["winner"] == 0 for r in rows if arm in r["comparisons"]}
    a, b = decisions(first), decisions(second)
    keys = sorted(a.keys() & b.keys())
    return {"matched": len(keys), "kept": [k for k in keys if a[k] and b[k]],
            "gained": [k for k in keys if not a[k] and b[k]], "lost": [k for k in keys if a[k] and not b[k]],
            "missed": [k for k in keys if not a[k] and not b[k]]}


def inspect(r, arm, full=False):
    print(r["qid"], r["brief"])
    for k in ("system", arm):
        if k not in r["arms"]:
            continue
        print(k, " / ".join(str(why["reason"]) for why in r["arms"][k].get("dropped", [])))
        for j, i in enumerate(r["arms"][k]["ideas"]):
            c = i.get("创意", {})
            print(" ", j + 1, c.get("岗位", ""), c.get("知识编号", ""),
                  display(slim(i)) if full else slim(i)["picture"] + "｜" + slim(i)["line"])
    comp = r["comparisons"].get(arm)
    if comp:
        for v in comp["votes"]:
            location = str(v["index"] + 1) if "index" in v else ""
            print(" ", ("网" if v["team"] == 0 else "对") + location if "team" in v else v["groups"],
                  v["why"], v.get("risk", ""))


def audit(data, arm="general"):
    """重放混排和每张原始票。任何结果都不能靠手工改总数获得。"""
    from arena import order, LETTERS
    for r in data:
        q = r["qid"]
        a, b = [r["arms"][name]["ideas"] for name in ("system", arm)]
        sizes = (len(a), len(b))
        comp = r["comparisons"][arm]
        if arm == "again" and not any(sizes):
            if comp != {"count": 0, "size": 0, "votes": []}:
                raise ValueError(f"{q} 未交付不应存在画面分组")
            continue
        if len(comp["votes"]) != 3:
            raise ValueError(f"{q} 票数错误")
        for j, v in enumerate(comp["votes"]):
            seq = order(q, sizes, j)
            if [list(pair) for pair in seq] != v["order"]:
                raise ValueError(f"{q} 顺序错误")
            if arm == "again":
                if sorted("".join(v["groups"])) != list(LETTERS[:sum(sizes)]) or not all(v["groups"]):
                    raise ValueError(f"{q} 分组不完整")
            elif all(sizes):
                if v.get("best") not in list(LETTERS[:sum(sizes)]):
                    raise ValueError(f"{q} 未选择实际交付的作品")
                pos = LETTERS.index(v["best"])
                if seq[pos] != (v["team"], v["index"]):
                    raise ValueError(f"{q} 选项映射错误")
            elif v["team"] != int(not a) or v.get("best") is not None:
                raise ValueError(f"{q} 缺交判定错误")
        if arm == "again":
            if (comp["count"] != statistics.median(len(v["groups"]) for v in comp["votes"])
                    or comp["size"] != sum(sizes)):
                raise ValueError(f"{q} 画面数量错误")
        elif comp["winner"] != int(sum(v["team"] for v in comp["votes"]) >= 2):
            raise ValueError(f"{q} 胜负不一致")
    return len(data)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("stage")
    cli.add_argument("group", nargs="?")
    cli.add_argument("--arm", default="general", choices=["general", "random", "all", "again"])
    cli.add_argument("--show", action="store_true")
    cli.add_argument("--full", action="store_true")
    cli.add_argument("--losses", action="store_true")
    cli.add_argument("--previous")
    opts = cli.parse_args()
    data = rows(opts.stage, opts.group)
    done = [r for r in data if opts.arm in r["comparisons"]]
    print("核票", audit(done, opts.arm), "已生成", len(data))
    report = describe(data, opts.arm)
    print({k: v for k, v in report.items() if k not in ("won", "best_method")})
    if opts.previous:
        print(compare_rounds(rows(opts.previous, opts.group), data, opts.arm))
    if opts.show or opts.full or opts.losses:
        for row in data:
            if opts.losses and row["qid"] not in report.get("lost", []):
                continue
            inspect(row, opts.arm, opts.full)
