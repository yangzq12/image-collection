"""按 docs/think-exam.md 执行文字对照试验。除明确的运行子命令外不调用模型。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path
import random
import re
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import llm
from flow import Flow, run, S, E, L, T
from net import Net, Store, DATA, SHORT
from quality import added_claims, too_close

EXAM = DATA / "exam"
OUT = EXAM / "results"
DEV = tuple(f"D{n:02}" for n in range(1, 13))
FINAL = tuple(f"F{n:02}" for n in range(1, 41)) + tuple(f"H{n:02}" for n in range(1, 9))
REPEAT = DEV[:3] + ("D05", "D08", "D12")
ABLATE = DEV[:6] + ("D10", "D12")
GROUPS = {"dev": DEV, "final": FINAL, "again": REPEAT, "repeat": FINAL[:6], "ablate": ABLATE}
HOLD_SHA = "8d14cc271e0cb05c5bdc4db51470edf4babed1862e6a751d5c869250d3545996"
FINAL_SHA = "832946a6fa95d46db81d6d07b61a8f9e94bd6b738de924a566f4dfe46c7b49eb"
JUDGES = ("你是为本题挑选可交付作品的委托方。",
          "你是为本题挑选可执行方案的视觉编辑。",
          "你是为本题挑选传播方案的策划。")
LETTERS = "ABCDEF"


def read(file):
    return json.loads(file.read_text())


def write(file, data):
    file.parent.mkdir(exist_ok=True, parents=True)
    tmp = file.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(file)


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def version():
    files = [HERE / name for name in ("flow.py", "quality.py", "net.py", "conditions.tsv", "llm.py")]
    files.extend([HERE.parent / "search_text.py", *sorted((HERE / "rules").glob("*.md"))])
    files.extend([DATA / filename for filename in ("posts.json", "items.json", "links.json")])
    return hashlib.sha256("".join(digest(f) for f in files).encode()).hexdigest()


def evaluation_inputs():
    """冻结评审、混排和留存题来源。与写作程序和知识摘要分别核对。"""
    files = [HERE / "arena.py", HERE / "report.py", HERE / "storage.py", HERE / "calibration.json",
             HERE.parent / "docs/think-exam.md", EXAM / "holdout.json",
             *(DATA.parent / "observe" / n for n in ("needs-final-2.json", "cards.json", "library.json"))]
    return {str(f.relative_to(HERE.parent)): digest(f) for f in files}


def holdout():
    file = EXAM / "holdout.json"
    if digest(file) != HOLD_SHA:
        raise ValueError("留存清单已经改变")
    ids = read(file)
    cases = {p for c in read(DATA.parent / "observe/cards.json") for p in c["cases"]}
    reserved = sorted(set(ids) - cases,
                      key=lambda p: hashlib.sha256(("ic-v2-exam-20261228/" + p).encode()).hexdigest())[:8]
    if [ids.index(p) for p in reserved] != [58, 27, 61, 42, 48, 60, 39, 9]:
        raise ValueError("留存图顺序不符合预注册抽样")
    return reserved


@lru_cache
def topics(group):
    if group == "D":
        return [row["need"] for row in read(DATA.parent / "observe/needs-90.json")]
    if group == "F":
        file = DATA.parent / "observe/needs-final-2.json"
        if digest(file) != FINAL_SHA:
            raise ValueError("正式题库发生了改变")
        return [row["need"] for row in read(file)]
    if group == "H":
        recs = read(DATA.parent / "observe/library.json")
        return [f"{recs[p]['purpose']} 想表达的核心是{recs[p]['core']}" for p in holdout()]
    raise ValueError("无此题组")


def topic(qid):
    if not re.fullmatch(r"(D(?:0[1-9]|[1-8]\d|90)|[FH]\d\d)", qid):
        raise ValueError("题号格式不正确")
    if not qid.startswith("D"):
        if qid not in FINAL:
            raise ValueError("正式题号不正确")
        frozen = read(OUT / "seal.json") if (OUT / "seal.json").is_file() else {}
        if frozen.get("version") != version() or frozen.get("inputs") != evaluation_inputs():
            raise ValueError("请按预注册协议先冻结版本")
    return topics(qid[0])[int(qid[1:]) - 1]


class RandomNet(Net):
    """仅用于消融，生产代码不含随机派岗。"""
    def __init__(self, qid):
        super().__init__(store=Store())
        self.rng = random.Random("ablation/" + qid)

    def creative(self, read, n, key):
        if read["plain"]:
            return super().creative(read, n, key)
        pool = self.on("创意")
        self.rng.shuffle(pool)
        return [self.draw(p["id"], "创意") for p in pool[:n]]

    def draw(self, pid, layer):
        items = [i["id"] for i in self.of(pid)]
        self.rng.shuffle(items)
        return {"post": pid, "items": items[:SHORT[layer]], "why": ["盲测的随机岗位对照"]}

    def lower(self, layer, upstream, needs, query, key, creative, siblings=()):
        size = len(super().lower(layer, upstream, needs, query, key, creative, siblings))
        return [self.draw(p["id"], layer) for p in self.rng.sample(self.on(layer), size)]


def slim(idea):
    """两种写手统一到相同的可见字段。程序移除知识编号、得分及适用判断。"""
    if "创意" not in idea:
        return {k: idea[k] for k in ("truth", "picture", "line", "elements", "look")}

    def slots(layer):
        return [{"design": i["决定"], "why": i["为什么"]} for i in idea[layer].values()]
    c = idea["创意"]
    return {"truth": c["靠的真相"], "picture": c["画面"], "line": c["主要的一句字"],
            "elements": slots("元素"), "look": slots("表现")}


def system(qid, brief, arm, label, prior=None):
    flow = Flow(RandomNet(qid) if arm == "random" else Net.isolated(), keep=False)
    if prior:
        from net import topic_key
        flow.net.remember(topic_key(brief), brief, prior["trail"])
    execute = partial(llm.do, label=label)
    result = run(flow, brief, execute)
    return {k: result[k] for k in ("read", "ideas", "dropped", "trail")}


GENERAL = """你是资深创意总监、文案和视觉设计师，为题目想出一套能直接交给专业团队的图片思路。
先想 5 个真正不同的画面，各写成一行 candidates。认真比较，再把最好的 3 条分别写进 ideas。
每条都要有具体的题目洞察，让普通读者扫一眼就懂，过后记得。卖点、事实、承诺和使用场景准确。
不补造题目没给的数字、结构、认证或功效。题目是让人查找和照做的信息图时，直接设计清楚的图，不绕弯。
几条画面要有不同的核心动作、证据或视觉关系。不能只换文案、颜色或角度。
truth 是本题靠什么让人信服，一句话。picture 写观众眼前的具体画面，一两句，70 字以内。line 写最重要的一句画面文案，不需要就留空。
elements 为画面里有什么的 1 到 2 项关键决定，商品、人物、场景道具、文案、图形标注都可以。look 为让人怎样看到的 1 到 2 项关键决定，可从版式、机位、光影、配色、字体或材质上考虑。
每项 design 要具体到能照着做，一两句，90 字以内。why 一句话说这个决定为何帮助读者懂得主意。文字不要带过程、方法名或来源。"""


@lru_cache
def all_knowledge():
    f = Flow(keep=False)
    return "\n\n".join(f.post_text(pid, [i["id"] for i in f.net.of(pid)]) for pid in f.net.posts)


def control(brief, arm, label):
    slot = S(design=T, why=T)
    idea = S(truth=T, picture=T, line=T, elements=L(slot, 2), look=L(slot, 2))
    schema = S(candidates=L(T, 5), ideas=L(idea, 3))
    prompt = "题目　" + brief
    if arm == "all":
        prompt = ("下面是供参考的全部知识。逐一核对适用条件，只用对这道题最管用的，不照搬例子。\n"
                  + all_knowledge() + "\n\n" + prompt)
    for retry in range(2):
        r = llm.ask(label, GENERAL, prompt, schema, limit=4800)
        issues = []
        if len(r["ideas"]) != 3 or len(r["candidates"]) != 5:
            issues.append("需要 5 个候选和 3 个完整方案")
        pictures = []
        for i in r["ideas"]:
            if not i["truth"].strip() or not i["picture"].strip() or not i["elements"] or not i["look"]:
                issues.append("每条须有真相、画面、元素和表现")
            if any(not s["design"].strip() or not s["why"].strip() for s in i["elements"] + i["look"]):
                issues.append("每项要给决定和理由")
            if any(too_close(i["picture"], p) for p in pictures):
                issues.append("画面重复")
            pictures.append(i["picture"])
            extra = added_claims(brief, i["truth"], i["picture"], i["line"], *(x["design"] for x in i["elements"]))
            if extra:
                issues.append("题目未给以下数字或承诺　" + "、".join(extra))
        if not issues:
            return r
        prompt += "\n上次答案校验未过，请修正并重写完整答案。\n" + "\n".join(issues)
    raise ValueError("对照回答不合要求　" + "，".join(issues))

RUBRIC = """只看本题和已匿名的候选方案，不猜来源。你只能为实际用途选一条。候选顺序没有含义。
先看是否准确解决题目要说的事，普通人一眼能否理解。事实错误、虚构承诺、缺少关键信息或违背用途要扣分。
再看有没有贴切而能记住的主意，画面本身能否说明问题，元素和表现决定能否执行。用一句漂亮话解释一个普通画面，分数不应更高。
通知、参数和步骤图看最关键的信息能否读对并照做。其他题在能懂的基础上，更愿意为有新意且贴合的画面付费。
文字长短、专业名词多少和先后位置都不能作为理由。选出唯一 best。why 只说它赢在画面上的哪一处，45 字内。risk 指出另一条具体的问题，包含候选字母，45 字内。"""


def order(qid, sizes, j):
    rng = random.Random(f"mix-v1/{qid}/{j}")
    seq = [(team, i) for team, n in enumerate(sizes) for i in range(n)]
    rng.shuffle(seq)
    if all(sizes):
        first = (int(qid[1:]) + j) % 2
        if seq[0][0] != first:
            k = next(idx for idx, row in enumerate(seq) if row[0] == first)
            seq[0], seq[k] = seq[k], seq[0]
    return seq


def display(idea):
    if isinstance(idea, str):
        return idea

    def choices(rows):
        return "\n".join("  " + r["design"] + "（" + r["why"] + "）" for r in rows)
    return "\n".join(["依据　" + idea["truth"], "画面　" + idea["picture"], "文案　" + (idea["line"] or "无"),
                      "元素", choices(idea["elements"]), "表现", choices(idea["look"])])


def judge(qid, brief, a, b, j, label):
    arms = (a, b)
    seq = order(qid, [len(a), len(b)], j)
    letters = LETTERS[:len(seq)]
    if not a or not b:
        return {"team": int(not a), "best": None, "why": "有一方没有交付", "risk": "", "order": seq}
    parts = [f"原始题目\n{brief}"]
    for letter, (x, k) in zip(letters, seq):
        parts.append(f"方案 {letter}\n{display(arms[x][k])}")
    answer = llm.ask(label, JUDGES[j] + RUBRIC, "\n\n".join(parts), S(best=E(*letters), why=T, risk=T),
                     limit=1000, scope=f"review-{j}")
    team, index = seq[letters.index(answer["best"])]
    return {**answer, "team": team, "index": index, "order": seq}


def review(qid, brief, a, b, label):
    votes = [judge(qid, brief, a, b, j, label) for j in range(3)]
    return {"winner": int(sum(v["team"] for v in votes) >= 2), "votes": votes}


def diversity(qid, a, b, label):
    rules = """把同一道题的图片思路按「实际会画出几个不同画面」分组。只看核心动作、用作证据的物件关系、情境和视觉机制。
只改说法、人物身份、镜头角度、字体、颜色、布局、同类摆件、时间或数量，仍然是同一个画面。
核心动作或证据真的变了才算不同。groups 中每个字符串只包含同组的字母，例如 ["AC","B","D"]。
每个字母只出现一次。why 用一两句话交代合并和区分的理由。"""
    votes = []
    for j in range(3):
        seq = order(qid, (len(a), len(b)), j)
        if not seq:
            return {"count": 0, "size": 0, "votes": []}
        letters = LETTERS[:len(seq)]
        rows = [f"{k}　{(a, b)[team][idx]['picture']}" for k, (team, idx) in zip(letters, seq)]
        for attempt in range(2):
            data = llm.ask(label, JUDGES[j] + rules, "\n".join(rows), S(groups=L(T, len(seq)), why=T),
                           scope=f"group-{j}-{attempt}", limit=1200)
            if all(data["groups"]) and sorted("".join(data["groups"])) == list(letters):
                break
        else:
            raise ValueError("画面分组不完整")
        votes.append({**data, "order": seq})
    return {"count": sorted(len(v["groups"]) for v in votes)[1], "size": len(a) + len(b), "votes": votes}


def calibrate(workers):
    pairs = read(HERE / "calibration.json")
    if len(pairs) != 10:
        raise ValueError("校准题数量变化")
    def test(row):
        k, (brief, stronger, weaker) = row
        qid = f"C{k:02}"
        r = review(qid, brief, [stronger], [weaker], "校准·" + qid)
        print(qid, "".join(str(v["team"]) for v in r["votes"]), flush=True)
        return r
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(test, enumerate(pairs, 1)))
    scores = [sum(r["votes"][j]["team"] == 0 for r in rows) for j in range(3)]
    write(OUT / "calibration.json", {"scores": scores, "rows": rows, "test": digest(HERE / "calibration.json")})
    print("校准结果", scores, llm.budget(), flush=True)
    if min(scores) < 8:
        raise ValueError("至少一位评审没有通过校准")


def file_for(stage, qid):
    if not re.fullmatch("[a-z0-9_-]{1,32}", stage) or not re.fullmatch("[DFH][0-9]{2}", qid):
        raise ValueError("阶段或题号格式不正确")
    return OUT / stage / (qid + ".json")


def one(stage, qid, arms, compare):
    start = time.monotonic()
    target = file_for(stage, qid)
    brief = topic(qid)
    data = read(target) if target.exists() else {"qid": qid, "brief": brief, "version": version(),
                                                "arms": {}, "comparisons": {}}
    if data["version"] != version() or data["brief"] != brief:
        raise ValueError("已存结果与当前版本或题干不同，请另建阶段")
    for arm in arms:
        if arm in data["arms"]:
            continue
        label = f"{stage}·{qid}·{arm}"
        if arm in ("general", "all"):
            result = control(brief, arm, label)
        elif arm in ("system", "random", "again"):
            first = data["arms"]["system"] if arm == "again" else None
            result = system(qid, brief, arm, label, first)
        else:
            raise ValueError("未知试验组 " + arm)
        data["arms"][arm] = result
        write(target, data)
        print(stage, qid, arm, len(result["ideas"]), round(time.monotonic() - start, 1), flush=True)
    for arm in compare:
        if arm in data["comparisons"]:
            continue
        label = f"{stage}·{qid}·盲测·{arm}"
        a, b = [[slim(i) for i in data["arms"][k]["ideas"]] for k in ("system", arm)]
        if arm == "again":
            verdict = diversity(qid, a, b, label)
            msg = str(verdict["count"]) + "/" + str(verdict["size"])
        else:
            verdict = review(qid, brief, a, b, label)
            msg = "".join("网" if v["team"] == 0 else "对" for v in verdict["votes"])
        data["comparisons"][arm] = verdict
        write(target, data)
        print(stage, qid, "vs", arm, msg, round(time.monotonic() - start, 1), llm.budget()["spent"], flush=True)


def run_group(stage, group, arms, compare, workers=1):
    selected = GROUPS.get(group, tuple(group.split(",")))
    if len(set(selected)) != len(selected):
        raise ValueError("重复题目")
    if any(not q.startswith("D") for q in selected) and stage != "official":
        raise ValueError("正式题只能写入 official 目录")
    if stage == "official" and any(q not in FINAL for q in selected):
        raise ValueError("开发题不能写入正式结果")
    failures = []
    active = version()
    def take(qid):
        if active != version() or len(failures) >= 2:
            failures.append(qid)
            return
        try:
            one(stage, qid, arms, compare)
        except Exception as exc:
            failures.append(qid)
            print("未完成", qid, type(exc).__name__, str(exc)[:180], flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(take, selected))
    print("账本", llm.budget(), flush=True)
    if failures:
        raise SystemExit("未完成　" + ",".join(failures))


def seal():
    c = read(OUT / "calibration.json")
    if (len(c["scores"]) != len(JUDGES) or min(c["scores"]) < 8
            or c["test"] != digest(HERE / "calibration.json")):
        raise ValueError("评审尚未通过校准")
    target = OUT / "seal.json"
    if target.exists():
        raise ValueError("正式评测已有冻结版本")
    import subprocess
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain", "--", "think", "data/think",
                                     "search_text.py"], cwd=HERE.parent, text=True)
    if status.strip():
        raise ValueError("冻结前请先记录代码和知识改动")
    inputs = evaluation_inputs()
    if inputs["data/observe/needs-final-2.json"] != FINAL_SHA:
        raise ValueError("正式题库发生了改变")
    write(target, {"version": version(), "revision": revision, "protocol": inputs["docs/think-exam.md"],
                   "inputs": inputs, "calibration": c["scores"], "when": time.strftime("%F %T %z"),
                   "identifiers": holdout()})


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    cli.add_argument("cmd", choices=("calibrate", "seal", "run"))
    cli.add_argument("stage", nargs="?", default="v0")
    cli.add_argument("group", nargs="?", default="dev")
    cli.add_argument("--arms", default="system,general")
    cli.add_argument("--compare", default="general")
    cli.add_argument("--workers", type=int, choices=(1, 2, 3), default=1)
    args = cli.parse_args()
    if args.cmd == "calibrate":
        calibrate(args.workers)
    elif args.cmd == "seal":
        seal()
    else:
        run_group(args.stage, args.group, [x for x in args.arms.split(",") if x],
                  [x for x in args.compare.split(",") if x], args.workers)
