"""重放开发题的五岗同分选择。只读公开题目、审题和票，不连接模型或运行库。"""
import argparse
from collections import Counter
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import read, require, write
from net import DATA, Net

DOCS = DATA.parents[1] / "docs"
READS = DOCS / "routing-inputs.json"
SUMMARY = DOCS / "routing-results.json"
PILOT = DOCS / "think-research/evidence/pilot"
DEV = tuple(f"D{i:02}" for i in range(1, 13))
POSTS = ("D1", "D2", "D3", "D4", "D5")


def release():
    rows = [json.loads(line) for line in (DOCS / "evaluation/release.jsonl").read_text().splitlines()]
    require(tuple(r["qid"] for r in rows) == DEV, "限 12 道开发题")
    return rows


def extract():
    """只提取开发题审题和先导小试的编号，不带全文请求、试验会话或生产记录。"""
    scores = {}
    for row in release():
        qid = row["qid"]
        raw = read(DATA / f"exam/results/release/{qid}.json")
        require(raw["qid"] == qid and raw["brief"] == row["brief"] and raw["version"] == row["version"], qid)
        item = raw["arms"]["system"]["read"]
        scores[qid] = {k: item[k] for k in (
            "subject", "kind", "use", "audience", "message", "facts", "hard", "plain", "fit")}
    pool = read(PILOT / "pool-map.json")

    def lines(name, n):
        return [v.split("\t") for v in (PILOT / f"{name}-{n}.tsv").read_text().splitlines()]

    roles = [{k: role for k, role, _ in lines("role", n)} for n in (1, 2)]
    picks = [{k: choices for k, *choices in lines("best", n)} for n in (1, 2, 3)]
    return {"reads": scores, "pilot": {"pool": {k: [v["arm"], v.get("role") or "", roles[0][k], roles[1][k]]
                             for k, v in sorted(pool.items())}, "picks": picks}}


def pilot(data):
    pool, picks = data["pool"], data["picks"]
    questions = {f"N{i:02}" for i in range(1, 13)}
    require(len(picks) == 3 and all(set(sheet) == questions for sheet in picks), "早期评选不齐")
    arms, chosen, posts = Counter(), Counter(), Counter()
    generic = [Counter(), Counter()]
    for key, (arm, role, a, b) in pool.items():
        require(key.split("-")[0] in questions and arm in ("G", "S", *POSTS), key)
        require((not role if arm == "G" else role in POSTS if arm == "S" else role == arm), key + " 岗位有误")
        arms[arm] += 1
        if arm == "G":
            generic[0][a] += 1
            generic[1][b] += 1
    for sheet in picks:
        for qid, ids in sheet.items():
            require(len(ids) == len(set(ids)) == 3 and all(k.startswith(qid+"-") for k in ids),
                    "每题须盲选三个不同候选 " + qid)
            for key in ids:
                arm, role, *_ = pool[key]
                chosen[arm] += 1
                if role:
                    posts[role] += 1
    return {"arms": dict(arms), "chosen": dict(chosen), "posts": dict(posts),
            "generic": [dict(c) for c in generic]}


def candidates(net, item):
    """只看首轮不同岗位。对口岗位不足时，同岗第二轮会重复，不可多算。"""
    if item["plain"]:
        return {}
    first = {}
    for path in net.creative(item, len(POSTS), "dev"):
        first.setdefault(path["post"], path["score"])
    require(set(first) == {f["post"] for f in item["fit"] if f["score"] >= 1}, "与资格不一致")
    return first


def assign(first, order):
    return sorted(first, key=lambda k: (-first[k], order.index(k)))[:3]


def replay(dev, reads, net):
    require(tuple(r["qid"] for r in dev) == DEV and set(reads) == set(DEV), "不能使用试卷或其他题目")
    require(tuple(p["id"] for p in net.on("创意")) == POSTS and not net.store.file, "只在五个原岗和空白历史中重放")
    orders = list(itertools.permutations(POSTS))
    totals = [Counter() for _ in orders]
    eligible, high, votes, actual = (Counter() for _ in range(4))
    questions = []
    for row in dev:
        qid = row["qid"]
        item = reads[qid]
        first = candidates(net, item)
        require(not first or len(first) >= 3, "开发题须有至少三个候选岗位")
        sent = [p["post"] for p in net.creative(item, 3, "dev")]
        system = row["arms"]["system"]
        require(not system["dropped"] and sent == [t["post"] for t in system["trail"]], "首轮分配与归档不符 " + qid)
        actual.update(sent)
        preferred = [sent[v["index"]] for v in row["comparisons"]["general"]["votes"] if v["team"] == 0]
        votes.update(preferred)
        detail = {"qid": qid, "used": sent, "votes": preferred, "cutoff": []}
        questions.append(detail)
        if not first:
            require(sent == ["X"]*3, "直说误入五岗")
            continue
        require(assign(first, POSTS) == sent, "默认顺序有误 " + qid)
        eligible.update(first.keys())
        high.update(f["post"] for f in item["fit"] if f["score"] == 2)
        tied = [k for k, v in first.items() if v == first[sent[-1]]]
        if set(tied) - set(sent):
            detail["cutoff"] = tied
        for total, order in zip(totals, orders, strict=True):
            total.update(assign(first, order))
    stats = {}
    for key in POSTS:
        counts = [v[key] for v in totals]
        stats[key] = {"eligible": eligible[key], "fit2": high[key], "used": actual[key], "votes": votes[key],
                      "min": min(counts), "mean": round(sum(counts)/len(counts), 3), "max": max(counts)}
    distribution = Counter(sum(v[k] for k in POSTS[2:]) for v in totals)
    return {"questions": questions, "posts": stats, "direct": {"used": actual["X"], "votes": votes["X"]},
            "ties": sum(bool(x["cutoff"]) for x in questions), "orders": len(totals),
            "last_three": {str(k): distribution[k] for k in sorted(distribution)}}


def calculate(data):
    net = Net.isolated()
    try:
        return {"pilot": pilot(data["pilot"]), "dev": replay(release(), data["reads"], net)}
    finally:
        net.store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("extract", "build", "check"))
    options = parser.parse_args()
    if options.action == "extract":
        require(not READS.exists(), "保留已经提取的审题底稿")
        write(READS, extract())
    result = calculate(read(READS))
    if options.action in ("extract", "build"):
        write(SUMMARY, result)
    require(read(SUMMARY) == result, "分配复核未通过")
    print("先导票", result["pilot"]["chosen"])
    print("同分题", result["dev"]["ties"], "遍历顺序", result["dev"]["orders"])
    for key, value in result["dev"]["posts"].items():
        print(key, value)


if __name__ == "__main__":
    main()
