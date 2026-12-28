"""第六版信息图样本。旧标注回查、补看、独立编译。不修改第五版。"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent))
import build
import learn
from build import DATA, require, read, write

BASE = DATA / "learn/info"
MAP = DATA / "seed/labels-map.json"
GROUPS = (
    ("步骤", 10, "步骤|流程|顺序|安装|使用方法|操作|示范|说明书|教程|怎么用|第一步|依次|第[一二三四]步|装上|用法|拆卸|拼装|组装|分解图"),
    ("对照", 10, "对照|比较|对比|尺寸|规格|尺码|重量|配料|型号|价格|毫米|厘米|刻度|参数|容量|不同|区分|分栏|并排|优惠"),
    ("指认", 10, "箭头|图标|图示|图解|标签|引线|连线|虚线|刻度|图表|分格|示意图|标注|界面|指向|细节图|圆点|结构图"),
    ("字义", 6, "字形|字体|字重|变色|粗体|细体|加粗|斜体|花体|手写|换色|异色|衬线|变体|大小写"),
)


def verify_map():
    folder = DATA.parents[1] / "docs/think-research/evidence"
    mapping = read(folder/"sample-map.json")
    library = read(DATA.parent/"observe/library.json")
    texts = [line.split("\t") for line in (folder/"briefs.tsv").read_text().splitlines()[1:]]
    require(len(texts) == len(mapping) == len(set(mapping.values())) == 150, "原始标注缺失")
    require(all(library[mapping[i]]["core"] == c and library[mapping[i]]["purpose"] == p
                for i, p, c in texts), "标签来源与原文不符")
    for name in ("majority.json", "labels-EP-2.tsv", "labels-EP-3.tsv"):
        require((DATA/"seed"/name).read_bytes() == (folder/name).read_bytes(), "原标注不同")
    require(not MAP.exists() or mapping == read(MAP), "旧标注映射已有变化")
    write(MAP, mapping)


def legacy():
    mapping = read(MAP)
    require(set(mapping) == {f"I{i:03}" for i in range(1, 151)} and len(set(mapping.values())) == 150,
            "需要 150 个不重复的原图编号")
    prior = set(read(DATA/"exam/holdout.json")) | set(read(DATA/"seed/pics-map.json").values())
    for file in (DATA/"learn").glob("b[0-9]*/map.json"):
        prior.update(read(file).values())
    require(not prior.intersection(mapping.values()), "标注和留存或首批学习重合")
    return {pic: k for k, pic in mapping.items()}


def sample():
    library, plans = learn.plans()
    old = legacy()
    require(set(old) <= library.keys(), "旧图标注缺少原始记录")
    seen = learn.exclude(DATA) | set(old)
    overlap = {}
    for batch in ("b2", "b3"):
        for k, row in plans[batch]["selection"].items():
            p = row["pic"]
            seen.add(p)
            if p in old:
                overlap[batch+"-"+k] = {"pic": p, "label": old[p]}
    prior = read(learn.BASE/"catalog.json")["methods"]
    affected = {m["id"]: [e["ref"] for e in m["examples"] if e["pic"] in old]
                for m in prior if any(e["pic"] in old for e in m["examples"])}
    pool = learn.eligible(library, seen)
    used = {learn.normal(library[p]["core"]) for p in seen if p in library and library[p].get("core")}
    result = {}
    for field, count, pattern in GROUPS:
        candidates = []
        for p, row in pool.items():
            goal = " ".join([row["core"], row.get("purpose") or ""])
            visual = " ".join([row["idea"], *(k["see"] for k in row["keys"])])
            score = 2*len(set(re.findall(pattern, goal))) + len(set(re.findall(pattern, visual)))
            if score:
                candidates.append((-score, learn.stable(f"info-1:{field}:{p}"), p))
        take = 0
        for _, _, p in sorted(candidates):
            core = learn.normal(pool[p]["core"])
            if not core or core in used:
                continue
            used.add(core)
            result[f"R{len(result)+1:02}"] = {"pic": p, "purpose": field}
            take += 1
            if take == count:
                break
        require(take == count, "新图不足 " + field)
    return {"batch": "info", "strategy": "信息图-1", "eligible": len(pool), "overlap": overlap,
            "affected": affected, "selection": result}


def compile_info(plan):
    """临时编译使用独立前缀，构图与标注提案不会进入正式图谱或改变旧例。"""
    rows = learn.reviewed(plan, read(BASE/"review.json"))
    specs = read(BASE/"methods.json")
    with tempfile.TemporaryDirectory(prefix="think-info-") as home:
        dst = Path(home)/"think"
        learn.copy_inputs(DATA, dst)
        folder = dst/"learn/b4info"
        write(folder/"map.json", {r["pic"]: r["image"] for r in rows})
        write(folder/"points-01.json", rows)
        subjects = read(dst/"learn/subjects.json")
        for row in rows:
            require(row["image"] not in subjects and row["image"] not in legacy(), "图已参与其他批次")
            subjects[row["image"]] = {"subject": row["subject"], "category": row["cat"]}
        write(dst/"learn/subjects.json", subjects)
        write(dst/"learn/methods.json", read(dst/"learn/methods.json")+specs)
        points, items, _ = build.prepare(dst)
    base = read(DATA/"items.json")
    require(items[:len(base)] == base, "不能改动第五版知识")
    pts = {p["id"]: p for p in points if p["id"].startswith("b4info-")}
    terms = learn.validate_methods(specs, pts)
    extra = items[len(base):]
    require(len(extra) == len(specs), "新增知识数不一致")
    for item in extra:
        require(item["support"]["subjects"] >= 2
                and item["status"] == "在用", item["id"]+" 未满足两个不同主体要求")
    return {"items": extra, "terms": {k: list(values) for k, values in terms.items()},
            "source": learn.digest({"plan": plan, "review": rows, "specs": specs}),
            "counts": {"inspected": len(rows), "skipped": sum(not r["points"] for r in rows),
                       "points": len(pts), "by_post": dict(Counter(p["role"] for p in pts.values()))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sample", "show", "build", "check"))
    arg = parser.parse_args().action
    if arg == "sample":
        verify_map()
        require(not (BASE/"plan.json").exists(), "补学清单已有，不能覆盖")
        write(BASE/"plan.json", sample())
    plan = read(BASE/"plan.json")
    require(plan == sample(), "补学清单已变化")
    print("补学", len(plan["selection"]), "重合", len(plan["overlap"]), "涉及", plan["affected"])
    if arg == "show":
        library = read(DATA.parent/"observe/library.json")
        for k, v in plan["selection"].items():
            print(k, v["purpose"], v["pic"], library[v["pic"]]["core"], sep="\t")
    elif arg in ("build", "check"):
        catalog = compile_info(plan)
        if arg == "build":
            write(BASE/"catalog.json", catalog)
        require(read(BASE/"catalog.json") == catalog, "试用方法已变化")
        print(catalog["counts"], [v["id"] for v in catalog["items"] if v["status"] == "在用"])


if __name__ == "__main__":
    main()
