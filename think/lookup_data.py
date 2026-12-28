"""建立可复查的旧卡需求索引。复核样本不会写入服务使用的索引。"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).parent))
from build import DATA, read, require, write

INDEX = DATA / "lookup"
SOURCE = INDEX / "references.json"
SPLIT = INDEX / "sources.json"
SEED = "method-lookup-1/"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def short(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def groups(records):
    """相同图片编号后缀、同一句或相近核心意思的记录放在同一组。"""
    parent = {p: p for p in records}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def join(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    def pairs(text):
        return {text[i:i+2] for i in range(len(text)-1)}

    seen, grams, reverse = {}, {}, defaultdict(list)
    for pic in sorted(records):
        brief = records[pic]
        core, purpose = short(brief["core"]), short(brief.get("purpose") or "")
        require(bool(core), "核心意思为空")
        keys = [("pic", pic.split("/")[-1]), ("core", core)]
        if len(purpose) >= 12:
            keys.append(("purpose", purpose))
        for key in keys:
            if key in seen:
                join(pic, seen[key])
            seen[key] = pic
        if len(core) >= 9:
            tokens = pairs(core)
            counts = Counter(p for term in tokens for p in reverse[term])
            for other, common in counts.items():
                if 10*common >= 4*(len(tokens)+grams[other]):
                    join(pic, other)
            grams[pic] = len(tokens)
            for t in tokens:
                reverse[t].append(pic)
    return {pic: find(pic) for pic in sorted(records)}


def learned():
    used = {e["pic"] for f in (DATA / "seed").glob("cards-*.json")
            for m in read(f) for e in m["examples"]}
    used.update(e["pic"] for m in read(DATA / "items.json") for e in m["examples"]+m["additional"])
    used.update(read(DATA / "learn/b1/map.json").values())
    for batch in ("b2", "b3"):
        used.update(row["pic"] for row in read(DATA / "learn/rounds" / batch / "plan.json")["selection"].values())
    return used


def split():
    obs = DATA.parent / "observe"
    cards, lib = read(obs/"cards.json"), read(obs/"library.json")
    label = defaultdict(set)
    current = {m["id"]: m for m in read(DATA / "items.json") if m["src"] == "seed"}
    require(len(cards) == len(current) == 64, "卡片或方法数变化，需重新核对映射")
    checked = set()
    for card in cards:
        code = "C" + card["id"].removeprefix("m")
        require(code in current and code not in checked, "卡号未对应")
        checked.add(code)
        item = current[code]
        examples = item["examples"] + item["additional"]
        require({e["pic"] for e in examples} <= set(card["cases"]), code + " 例证并非来自同一张卡")
        for pic in card["cases"]:
            label[pic].add(code)
    holdout = set(read(DATA / "exam/holdout.json"))
    prior = learned()
    root = groups({pic: lib[pic] for pic in set(label) | prior | holdout})
    no_use, known = {root[p] for p in holdout}, {root[p] for p in prior}
    buckets = {name: [] for name in ("retrieve", "develop", "verify", "exclude")}
    for pic in sorted(label):
        r = root[pic]
        slot = int(digest(SEED+r), 16) % 10
        kind = ("exclude" if r in no_use else "retrieve" if r in known or slot < 6 else
                "develop" if slot < 8 else "verify")
        buckets[kind].append({"pic": pic, "methods": sorted(label[pic]),
                              "core": lib[pic]["core"], "purpose": lib[pic]["purpose"]})
    meta = {"version": SEED, "linked": len(label), "raw_excluded": len(holdout & set(label)),
            "raw_learned": len(prior & set(label)), "groups": len(set(root[p] for p in label)), "buckets": {}}
    for name, rows in buckets.items():
        meta["buckets"][name] = {
            "count": len(rows), "groups": len({root[r["pic"]] for r in rows}),
            "methods": len({k for r in rows for k in r["methods"]}),
            "ids": digest("\n".join(r["pic"] for r in rows)),
            "digest": digest(json.dumps(rows, ensure_ascii=False, sort_keys=True))}
    require(sum(b["groups"] for b in meta["buckets"].values()) == meta["groups"], "分组存在重叠")
    return meta, buckets


def rebuild(publish=False):
    meta, buckets = split()
    if publish:
        write(SOURCE, buckets["retrieve"])
        write(SPLIT, meta)
    require(read(SOURCE) == buckets["retrieve"] and read(SPLIT) == meta, "索引或清单有变化")
    return meta, buckets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "check"])
    args = parser.parse_args()
    counts, _ = rebuild(args.action == "build")
    print("旧卡关联图", counts["linked"], "独立组", counts["groups"], "直接留存重合", counts["raw_excluded"])
    for key, b in counts["buckets"].items():
        print(key, b["count"], "张，", b["groups"], "组，", b["methods"], "条方法，清单", b["ids"][:12])


if __name__ == "__main__":
    main()
