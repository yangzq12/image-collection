"""仅复核找回历史做法的排名。无写手请求，不做成稿优劣判断。"""
import argparse
from collections import defaultdict
import hashlib
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from lookup_data import rebuild, INDEX, DATA
from build import read, write, require
from lookup_rank import inputs, combined, visible, guided
from net import Net
from storage import Store

# 开发阶段预定义有限组算术组合。正数是加权相加，不据个别题目加提示或改词表。
VARIANTS = {
    "frozen": {},
    "method": {"method": 1},
    "case": {"example": 1},
    "three": {"three": 1},
    "group": {"group": 1},
    "mix": {"example": .5, "group": .5},
    "mix2": {"example": 1, "group": 1},
    "all": {"example": .5, "group": 1, "method": .5},
    "wide": {"group": 2},
    "only": {"base": 0, "group": 1},
    "nearest": {"base": 0, "example": 1},
}


def by_terms(net, query):
    """逐词包含为界面的原方法。在同样的 64 条创意方法中找，不加入空结果。"""
    words = query.lower().strip().split()
    out = []
    for item in net.items.values():
        key = item["id"]
        if not key.startswith("C"):
            continue
        p = net.posts[item["post"]]
        strong = " ".join([item["name"], key, p["name"], p["job"], *net.conditions.index[key]]).lower()
        refs = [e[t] for e in item["examples"]+item["additional"] for t in ("subject", "category", "say", "see")]
        broad = " ".join([item[p] for p in ("why", "how", "when", "check")]+refs).lower()
        ranks = [4 if w in strong else 1 if w in broad else 0 for w in words]
        if ranks and min(ranks):
            out.append((-sum(ranks), key))
    return [k for _, k in sorted(out)]


def combine(rows, context, config):
    def sort_key(row):
        key = row["id"]
        value = row["score"]*config.get("base", 1)
        value += sum(w*context[k][key] for k, w in config.items() if k != "base")
        return -round(value, 6), key
    return [r["id"] for r in sorted(rows, key=sort_key)]


def score(ranks):
    return {"total": len(ranks), "first": ranks.count(1),
            "three": sum(0 < n <= 3 for n in ranks), "five": sum(0 < n <= 5 for n in ranks),
            "mrr": round(sum(1/n for n in ranks if n)/len(ranks), 4)}


def run(rows, variants=VARIANTS):
    result = {}
    with closing(Store()) as db:
        net = Net(store=db)
        for field in ("full", "core"):
            hits = defaultdict(list)
            creative = defaultdict(list)
            for row in rows:
                goals = row["methods"]
                query = row["core"] if field == "core" else row["purpose"]+" "+row["core"]
                base, ctx = inputs(net, query)
                options = {"exact": by_terms(net, query)}
                for key, weights in variants.items():
                    options[key] = combine(base, ctx, weights)
                chosen = combined(base, ctx)
                if "mix2" in options:
                    assert [x["id"] for x in chosen] == options["mix2"]
                traces = list(visible(net, query, chosen, ctx))
                options["visible"] = [x["id"] for x in traces]
                options["guided"] = [x["id"] for x in guided(traces)]
                # 当前界面中 C50 和 C53 分在制作岗位。另记其余 62 条的实际创意层结果。
                current = [x for x in traces if net.items[x["id"]]["post"].startswith("D")]
                if any(net.items[g]["post"].startswith("D") for g in goals):
                    for key, subset in (("layer", current), ("layer_guided", guided(current))):
                        creative[key].append(next((j for j, x in enumerate(subset, 1) if x["id"] in goals), 0))
                for key, order in options.items():
                    rank = next((n for n, k in enumerate(order, 1) if k in goals), 0)
                    hits[key].append(rank)
            result[field] = {key: score(ranks) for key, ranks in {**hits, **creative}.items()}
    return result


def show(result):
    for label, row in result.items():
        print(label, "共", row["exact"]["total"], "条，首条 前三 前五 MRR")
        for key, cols in row.items():
            print(f"{key:<12}", cols["first"], cols["three"], cols["five"], cols["mrr"], "n=", cols["total"])


PREP = INDEX / "development.json"
HELD = INDEX / "verification.json"
BOTH = {k: VARIANTS[k] for k in ("frozen", "mix2")}


def version():
    root = DATA.parents[1]
    h = hashlib.sha256()
    for name in ("think/lookup_rank.py", "think/lookup_data.py", "think/lookup_eval.py",
                 "think/net.py", "search_text.py", "think/conditions.tsv", "data/think/items.json",
                 "data/think/posts.json", "data/think/lookup/sources.json", "docs/retrieval-protocol.md"):
        h.update(name.encode()+b"\0"+(root/name).read_bytes()+b"\0")
    return h.hexdigest()


def measure(action):
    _, sets = rebuild()
    if action in ("dev", "prepare", "check"):
        draft = {"version": version(), "primary": "mix2", "scored": run(sets["develop"])}
        if action == "dev":
            show(draft["scored"])
            return
        if action == "prepare":
            require(not PREP.exists() and not HELD.exists(), "已经固定，不能覆盖")
            write(PREP, draft)
            show(draft["scored"])
            print("固定索引和程序", draft["version"])
            return
        require(draft == read(PREP), "开发组或程序已变动")
    require(read(PREP)["version"] == version(), "程序或索引不再是准备时的版本")
    if action == "verify":
        require(not HELD.exists(), "复核结果已记录，请改用 check 重算")
    result = {"version": version(), "scored": run(sets["verify"], BOTH)}
    if action == "verify":
        write(HELD, result)
    require(result == read(HELD), "复核组统计有变化")
    show(result["scored"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dev", "prepare", "verify", "check"), default="dev", nargs="?")
    measure(parser.parse_args().action)
