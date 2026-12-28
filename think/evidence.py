"""导出可离线重算的文字试验。只列稿件、题源和选票，不带请求缓存、会话或生产反馈。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arena
import report

ROOT = arena.HERE.parent
EVIDENCE = ROOT / "docs/evaluation"
WEB = ROOT / "web/results.json"
RUNS = {
    **{f"v{n}": {"general": arena.DEV} for n in range(5)},
    "v5": {"general": arena.DEV, "again": arena.REPEAT},
    "v6": {"again": arena.REPEAT},
    "v7": {"again": arena.REPEAT},
    "release": {"general": arena.DEV, "again": arena.REPEAT,
                "random": arena.ABLATE, "all": arena.ABLATE},
    "official": {"general": arena.FINAL, "again": arena.FINAL[:6]},
}
DIRECTIONS = ("system", "random", "again")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def only(data, keys):
    return {k: data[k] for k in keys if k in data}


def proposal(item):
    if "创意" not in item:
        return {**only(item, ("truth", "picture", "line")),
                **{k: [only(row, ("design", "why")) for row in item[k]] for k in ("elements", "look")}}
    main = only(item["创意"], ("岗位", "知识编号", "靠的真相", "画面", "主要的一句字"))
    out = {"创意": main}
    for layer in ("元素", "表现"):
        out[layer] = {post: only(v, ("决定", "为什么", "知识编号")) for post, v in item[layer].items()}
    return out


def strip_arm(name, arm):
    out = {"ideas": [proposal(item) for item in arm["ideas"]]}
    for raw, public in zip(arm["ideas"], out["ideas"], strict=True):
        require(arena.slim(raw) == arena.slim(public), "删减字段改变了评审可见稿件")
    if name in DIRECTIONS:
        out["trail"] = [only(row, ("post", "item", "focus", "used_items")) for row in arm["trail"]]
        out["dropped"] = [only(row, ("post", "reason")) for row in arm["dropped"]]
    return out


def strip_vote(v):
    return only(v, ("best", "why", "risk", "team", "index", "order", "groups"))


def strip_verdict(result):
    return {**only(result, ("winner", "size", "count")), "votes": [strip_vote(v) for v in result["votes"]]}


def reduce_record(row, arms):
    """显式允许字段。可读材料不包含自动任务完整结果或生产思路编号。"""
    entry = only(row, ("qid", "brief", "version"))
    entry["arms"] = {name: strip_arm(name, row["arms"][name]) for name in ["system", *arms]}
    entry["comparisons"] = {name: strip_verdict(row["comparisons"][name]) for name in arms}
    return entry


def selected(data, arm):
    return [r for r in data if arm in r["comparisons"]]


def verify_arm(row, name):
    tag = row["qid"] + " " + name
    side = row["arms"][name]
    require(len(side["ideas"]) <= 3, tag + " 有多余交付")
    if name in DIRECTIONS:
        require(len(side["ideas"]) == len(side["trail"]), tag + " 路径数不一致")
        for item, path in zip(side["ideas"], side["trail"], strict=True):
            require(path["item"] == item["创意"]["知识编号"], tag + " 知识不一致")
            require(path["post"] == item["创意"]["岗位"].split()[0], tag + " 岗位不一致")
        if name == "again":
            keys = [(r["post"], r["item"], r.get("focus"))
                    for k in ("system", "again") for r in row["arms"][k]["trail"]]
            require(len(keys) == len(set(keys)), tag + " 复用了相同创意路径")
    else:
        require(len(side["ideas"]) == 3, tag + " 对照未按协议交齐")
    require(strip_arm(name, side) == side, tag + " 含无关字段")


def audit(stage, rows, frozen, layout=RUNS):
    """使用固定混排顺序，复核从候选标签到胜负、复问归组及样本分母。"""
    expected = layout[stage]
    ids = sorted({qid for keys in expected.values() for qid in keys})
    require([v["qid"] for v in rows] == ids, f"{stage} 多题、缺题或顺序错误")
    for r in rows:
        qid = r["qid"]
        if stage in ("release", "official"):
            require(r["version"] == frozen["version"], qid + " 版本不一致")
        correct = [arm for arm, group in expected.items() if qid in group]
        require(set(correct) == set(r["comparisons"]), qid + " 对照不齐")
        require(set(r["arms"]) == {"system", *correct}, qid + " 写手不齐")
        require(reduce_record(r, correct) == r, qid + " 记录含额外字段")
        for name in r["arms"]:
            verify_arm(r, name)
    for arm, group in expected.items():
        require(report.audit(selected(rows, arm), arm) == len(group), f"{stage} 的 {arm} 计票未覆盖全部题")
    return {k: report.describe(rows, k) for k in expected}


def calibration(dataset):
    test = arena.HERE / "calibration.json"
    require(arena.digest(test) == dataset["test"], "校准样例与记录不符")
    samples = arena.read(test)
    require(len(samples) == len(dataset["rows"]) == 10, "校准组数量错误")
    rows = [{"qid": f"C{i:02}", "arms": {"system": {"ideas": [sample[1]]}, "general": {"ideas": [sample[2]]}},
             "comparisons": {"general": v}}
            for i, (sample, v) in enumerate(zip(samples, dataset["rows"], strict=True), 1)]
    report.audit(rows)
    checks = [sum(r["votes"][i]["team"] == 0 for r in dataset["rows"]) for i in range(3)]
    require(checks == dataset["scores"] and min(checks) >= 8, "校准得分不符")
    return checks


def verify_observations(path, original_sha):
    """原始封存摘要保持不变。源码只核对去掉逐图还原词后的固定文本。"""
    actual = arena.digest(path)
    if actual == original_sha:
        return
    require(original_sha == "72e713b10065c84ef93da2ae8d3a80d647bfd96a73aad1fbab43f8faf747177c"
            and actual == "2b440f4a28a7039a3efeabff5663921f7aec32f156d8c35b463c1d4baf0607ad",
            "文字观察与封存的公开版本不符")
    private = path.with_name("restore-prompts.json")
    require(not private.is_symlink(), "还原资料不接受链接路径")
    if not private.exists():
        return
    records, prompts = arena.read(path), arena.read(private)
    require(records.keys() == prompts.keys(), "还原资料与观察条目不对应")
    for key, item in records.items():
        last = item.pop("unsure")
        item.update(restore_prompt=prompts[key], unsure=last)
    original = json.dumps(records, ensure_ascii=False, indent=1).encode("utf-8")
    require(hashlib.sha256(original).hexdigest() == original_sha, "重组后与原始观察摘要不符")


def verify_sources(frozen):
    """允许未来修改代码。用封版时的题源单独复核题目的身份和顺序。"""
    library = "data/observe/library.json"
    verify_observations(ROOT / library, frozen["inputs"][library])
    for name in ("data/observe/needs-final-2.json", "data/think/exam/holdout.json",
                 "data/observe/cards.json", "docs/think-exam.md"):
        require(arena.digest(ROOT / name) == frozen["inputs"][name], name + " 发生变化，请用封版提交核查")
    require(frozen["identifiers"] == arena.holdout(), "留存图序号不符")


def collect(stage, frozen):
    layout = RUNS[stage]
    rows = []
    for qid in sorted({q for group in layout.values() for q in group}):
        raw = arena.read(arena.file_for(stage, qid))
        require(raw["qid"] == qid, "记录与文件名不符")
        arms = [arm for arm, group in layout.items() if qid in group]
        require(set(arms) <= raw["comparisons"].keys(), f"{stage}/{qid} 还未完成")
        rows.append(reduce_record(raw, arms))
    audit(stage, rows, frozen)
    return rows


def check_map(runs):
    for name, rows in runs.items():
        for row in rows:
            qid = row["qid"]
            require(row["brief"] == arena.topics(qid[0])[int(qid[1:]) - 1], f"{name}/{qid} 题干变化")
    baseline = {r["qid"]: r["arms"]["general"] for r in runs["v0"]}
    for stage in ("v1", "v2", "v3", "v4", "v5", "release"):
        require(all(row["arms"]["general"] == baseline[row["qid"]] for row in runs[stage]), stage + " 对照变化")
    release = {r["qid"]: r for r in runs["release"]}
    for stage in ("v5", "v6", "v7"):
        for r in runs[stage]:
            target = release[r["qid"]]
            require(target["arms"]["system"] == r["arms"]["system"], "首答变化 " + stage)
            if stage == "v7":
                require(target["arms"]["again"] == r["arms"]["again"]
                        and target["comparisons"]["again"] == r["comparisons"]["again"], "复问变化 " + stage)


def save(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    part = path.with_suffix(f".{os.getpid()}.tmp")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def dump(value):
    # 元素和表现的先后使用原始字典的插入顺序，不能给键排序。
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def shown_digest(rows, layout=None):
    """复原各评审按字母阅读的次序与内容，含元素和表现的原始先后。"""
    h = hashlib.sha256()
    for r in rows:
        for name in sorted(r["comparisons"]):
            if layout is not None and r["qid"] not in layout.get(name, ()):
                continue
            teams = [r["arms"][t]["ideas"] for t in ("system", name)]
            for j, vote in enumerate(r["comparisons"][name]["votes"]):
                if name != "again" and vote.get("best") is None:
                    continue
                batch = []
                for team, index in vote["order"]:
                    idea = arena.slim(teams[team][index])
                    batch.append(idea["picture"] if name == "again" else arena.display(idea))
                h.update(dump([r["qid"], r["brief"], name, j, batch]).encode() + b"\n")
    return h.hexdigest()


def official_cost(entries):
    """只统计封版试验。预算留存编号、会话名和请求内容都不随档案发布。"""
    costs = {}
    incomplete = []
    for call in entries:
        stage, *parts = call.get("step", "").split("·")
        if stage != "official" or "ok" not in call:
            continue
        qid, kind, *step = parts
        require(qid in arena.FINAL and kind in {"system", "general", "盲测", "again"}, "试验费用记录无法识别")
        require(call.get("model") == arena.llm.TEXT and not call.get("uncertain"), "正式试验调用尚未确认")
        group = "复问" if kind == "again" or step == ["again"] else "首次"
        who = {"system": "知识库", "again": "知识库", "general": "无库写手", "盲测": "评审"}[kind]
        key = group + "·" + who
        row = costs.setdefault(key, {"calls": 0, "in": 0, "out": 0, "cached": 0, "usd": 0})
        inputs, outputs = call["tokens"]
        row["in"] += inputs
        row["out"] += outputs
        row["cached"] += call["cached"]
        row["calls"] += 1
        row["usd"] = round(row["usd"] + call["usd"], 8)
        if not call["ok"]:
            incomplete.append({"id": qid, "group": key, "output": outputs})
    for name, row in costs.items():
        require(row["usd"] == arena.llm.usd(row["in"], row["out"], row["cached"]), "费用无法复算 " + name)
    return {"groups": costs, "interrupted": incomplete}


def save_archive():
    frozen = arena.read(arena.OUT / "seal.json")
    verify_sources(frozen)
    require(frozen["version"] == arena.version() and frozen["inputs"] == arena.evaluation_inputs(), "请用封版代码导出")
    c = arena.read(arena.OUT / "calibration.json")
    tests = {"test": c["test"], "scores": c["scores"], "rows": [strip_verdict(r) for r in c["rows"]]}
    require(calibration(tests) == frozen["calibration"], "校准与封版不符")
    runs = {stage: collect(stage, frozen) for stage in RUNS}
    check_map(runs)
    usage = official_cost(map(json.loads, arena.llm.LEDGER.read_text().splitlines()))
    require(set(usage["groups"]) == {"首次·知识库", "首次·无库写手", "首次·评审", "复问·知识库", "复问·评审"},
            "正式试验调用记录不完整")
    index = {"format": 1, "seal": {**frozen, "usage": usage}, "calibration": tests, "stages": {}}
    for stage, data in runs.items():
        path = EVIDENCE / (stage + ".jsonl")
        save(path, "".join(dump(row) + "\n" for row in data))
        original = [arena.read(arena.file_for(stage, row["qid"])) for row in data]
        shown = shown_digest(original, RUNS[stage])
        require(shown == shown_digest(data), f"{stage} 删减后呈现给评审的内容有变化")
        index["stages"][stage] = {"sha256": arena.digest(path), "shown_sha256": shown, "rows": len(data)}
    save(EVIDENCE / "index.json", json.dumps(index, ensure_ascii=False, indent=2) + "\n")


def read_archive():
    index = arena.read(EVIDENCE / "index.json")
    require(index["format"] == 1 and set(index["stages"]) == set(RUNS), "档案不完整")
    frozen = index["seal"]
    for group in frozen["usage"]["groups"].values():
        require(group["usd"] == arena.llm.usd(group["in"], group["out"], group["cached"]), "用量复核失败")
    verify_sources(frozen)
    require(calibration(index["calibration"]) == frozen["calibration"], "校准错误")
    runs, summary = {}, {}
    for stage in RUNS:
        path = EVIDENCE / (stage + ".jsonl")
        require(index["stages"][stage]["sha256"] == arena.digest(path), "档案摘要不匹配 " + stage)
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        require(index["stages"][stage]["rows"] == len(rows), "题数异常 " + stage)
        summary[stage] = audit(stage, rows, frozen)
        require(index["stages"][stage]["shown_sha256"] == shown_digest(rows), "稿件内容或展示顺序发生变化 " + stage)
        runs[stage] = rows
    check_map(runs)
    return runs, summary, frozen


def scoreline(row):
    c = row["comparisons"]["general"]
    votes = [v for v in c["votes"] if v.get("best")]
    count = sum(v["team"] == 0 for v in votes)
    return f"{count}/{len(votes)}" if votes else "缺交"


def first_choices(data):
    return {k: report.describe([r for r in data if r["qid"].startswith(k)]) for k in ("F", "H")}


def web_result(runs, stats, frozen):
    main = stats["official"]["general"]
    again = stats["official"]["again"]
    n = main["n"]
    groups = first_choices(runs["official"])
    require(n == 48 and again["n"] == 6, "不公布尚未完成的结果")
    wins = main["wins"]
    status = "达到" if wins >= 31 else "未达到"
    brief = (f"每题将两边作品混排，三个评审角度各选一条。按多数票，知识库在 {n} 题中获选 {wins} 题，"
             f"{status}事先约定的 31 题标准。")
    trials = stats["release"]
    rows = [{"id": row["qid"], "topic": row["brief"], "score": scoreline(row),
             "chosen": row["comparisons"]["general"]["winner"] == 0}
            for row in runs["official"]]
    metrics = [{"value": f"{wins} / 48", "name": "知识库胜题"},
               {"value": f"{groups['F']['wins']} / 40", "name": "新题胜数"},
               {"value": f"{groups['H']['wins']} / 8", "name": "留存题胜数"},
               {"value": f"{again['passed']} / 6", "name": "复问达标"}]
    note = (f"评审是同一模型的三次独立请求。系统交付 {main['left']} 条，对照交付 {main['right']} 条，"
            f"知识库获 {main['votes']}/{main['cast']} 张实投首选票。"
            "复问要求两次交满六条，其中至少五幅画面真正不同。结果仅代表本次文字盲评，图片选择另计。")
    return {"summary": brief, "metrics": metrics, "note": note, "rows": rows,
            "interruptions": frozen["usage"]["interrupted"],
            "version": frozen["revision"][:10],
            "repeat": [{"id": qid, "count": again["pictures"][qid], "size": again["delivered"][qid]}
                       for qid in arena.FINAL[:6]],
            "controls": [{"name": title, "wins": trials[k]["wins"], "n": trials[k]["n"]}
                         for k, title in (("random", "随机选岗和做法"), ("all", "一位写手看全部知识"))]}


def table_row(label, result):
    r = result
    return (f"| {label} | {r['wins']}/{r['n']} | {r['votes']}/{r['cast']} | "
            f"{r['left']}/{r['right']} | {r['length'][0]} / {r['length'][1]} |")


def text_report(runs, stats, frozen):
    results = web_result(runs, stats, frozen)
    datasets = runs["official"]
    official = stats["official"]
    released = stats["release"]
    main = official["general"]
    groups = first_choices(datasets)
    table = ["| 对照范围 | 知识库胜题 | 知识库实投首选 | 两边交稿数 | 可见字符均值 |",
             "| --- | ---: | ---: | ---: | ---: |"]
    lines = ["# 图片思路网络的封版验收", "", results["summary"], "", results["note"], "",
             f"冻结时间为 {frozen['when']}，代码提交 \x60{frozen['revision']}\x60，"
             f"写作与知识内容摘要 \x60{frozen['version']}\x60。", "",
             "## 一次正式盲评", "", *table, table_row("正式合计", main),
             table_row("未用过的文字新题", groups["F"]), table_row("旧库留存图转成的题", groups["H"]), "",
             f"均交满三稿的 {main['full'][1]} 题里，知识库获选 {main['full'][0]} 题。"
             f"三票意见有分歧的题共 {len(main['split'])} 道。"
             f"三个评审角度给知识库的实投票依次为 {'、'.join(map(str, main['judges']))}。", "",
             "票按委托方、视觉编辑、传播策划分别记录。每一票评的是唯一首选，统计多数时只看归属，"
             "同一边两条不同的稿件都拿到一票也可以获胜。缺交导致无对手时不计作实投选票。"
             "表中的交稿数和字数依次为知识库、对照。可见字符数包含分隔与固定字段名。", "",
             "## 调用与恢复", "",
             "| 正式试验步骤 | 请求数 | 输入 | 其中缓存 | 输出 | 估算美元 |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    costs = frozen["usage"]["groups"]
    for key in sorted(costs, reverse=True):
        row = costs[key]
        lines.append(f"| {key} | {row['calls']} | {row['in']} | {row['cached']} | {row['out']} | {row['usd']:.5f} |")
    lines += ["", f"合计约 {sum(v['usd'] for v in costs.values()):.5f} 美元，"
              "仅算正式两组题及六题复问的模型请求，包含未完成的请求。"
              "输入、缓存和输出按接口返回的 token 统计，费用按开发时的渠道倍率估算。", ""]
    partial = frozen["usage"]["interrupted"]
    if partial:
        bad = sorted({v["id"] for v in partial})
        clean = len(set(main["won"]) - set(bad))
        lines += [f"{'、'.join(bad)} 有 {len(partial)} 次响应没有完整返回。"
                  "只恢复未完成的步骤，使用原题、相同的参数和上限，保留首次完整稿。"
                  f"即使把发生过中断的题全部判负，知识库仍有 {clean}/48 道获选。", ""]
    lines += [
             "## 同题第二次是否真的换了画面", "",
             "三位评审分别对两次稿件的画面描述进行乱序归组，按核心动作、证据和视觉关系合并。"
             "逐题用三次分组数量的中位数。两次共交满 6 条且至少 5 组不同才算通过。", "",
             "| 样本 | 题号 | 两次交稿 | 三组判断 | 中位数 | 通过 |",
             "| --- | --- | ---: | ---: | ---: | --- |"]
    for stage, label in (("official", "正式"), ("release", "开发")):
        for row in selected(runs[stage], "again"):
            v = row["comparisons"]["again"]
            decisions = "、".join(str(len(x["groups"])) for x in v["votes"]) or "无"
            ok = "是" if v["count"] >= 5 and v["size"] == 6 else "否"
            lines.append(f"| {label} | {row['qid']} | {v['size']} | {decisions} | {v['count']} | {ok} |")
    lines += ["", "## 开发与消融", "", *table]
    for s in ("v0", "v1", "v2", "v3", "v4", "v5"):
        lines.append(table_row(s, stats[s]["general"]))
    lines += [table_row("发布版与随机上场", released["random"]),
              table_row("发布版与全知识写手", released["all"]), "",
              "v0 至 v5 反复使用同样的十二道旧题和同一份无库对照。v6、v7 与交付版复用了 v5 的首回答案，"
              "不作为额外首答样本。v1 的一题全弃，无实际首选。"
              "两项消融在同一组八道开发题上进行，只能用于探索。", "",
              "## 逐题核对", "",
              "| 题号 | 需求 | 知识库票 | 交稿数 | 多数首选 |",
              "| --- | --- | ---: | ---: | --- |"]
    for r in datasets:
        name = "知识库" if r["comparisons"]["general"]["winner"] == 0 else "通用模型"
        topic = r["brief"].replace("|", "｜").replace("\n", " ")
        lines.append(f"| {r['qid']} | {topic} | {scoreline(r)} | {len(r['arms']['system']['ideas'])} | {name} |")
    lines += ["", "## 能从结果得出什么", "",
              "- 同一模型兼任写手与评审。三次请求分别混排、有不同侧重点，仍然可能共享偏好。"
              "校准的十对明显强弱材料全部通过，不能证明模型能代替真正的委托方。",
              "- 评审看不到岗位与知识编号，但字数、句式、制作细节可能暴露来源。"
              "交稿少的一方可被选的机会更少。新题与第一代曾做过观察的留存题已分开列出。",
              "- 数量、结构和可执行性分开判断。多样性只说明能画出不同的画面，不能保证每一张都适合发布。",
              "- 没把考试中的输赢写回正式服务。线上采用与放弃会改变未来的排序，新增资料后结果也可能变化。",
              "", "## 如何复查", "",
              "执行 \x60.venv/bin/python -IB think/evidence.py check\x60，不调模型。"
              "程序从[索引](evaluation/index.json)核对摘要，重建混排，复核每次选择、弃稿与分组，"
              "再据此核验网页所示数字。完整的可见稿件和投票按题保存在"
              "[正式试验](evaluation/official.jsonl)和[交付版开发试验](evaluation/release.jsonl)。"
              "原始设计见[预登记协议](think-exam.md)，逐轮改动见[实施记录](think-log.md)。", ""]
    return "\n".join(lines)


def publish():
    save_archive()
    runs, stats, frozen = read_archive()
    save(ROOT / "docs/think-results.md", text_report(runs, stats, frozen))
    save(WEB, json.dumps(web_result(runs, stats, frozen), ensure_ascii=False, indent=1) + "\n")


def check():
    runs, stats, frozen = read_archive()
    require(web_result(runs, stats, frozen) == arena.read(WEB), "网页汇总与原始票不符")
    require(text_report(runs, stats, frozen) == (ROOT / "docs/think-results.md").read_text(), "文字报告与原始票不符")
    print("封版版本", frozen["revision"])
    for stage in ("release", "official"):
        for arm, result in stats[stage].items():
            print(stage, arm, result.get("wins", result.get("passed")), "/", result["n"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=("check", "publish"))
    opt = cli.parse_args()
    if opt.action == "publish":
        publish()
    check()
