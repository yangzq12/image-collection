"""用方法原文、适用条件和可追溯的图片案例检索。"""

import json
import re
from collections import Counter, defaultdict
from functools import lru_cache

from net import DATA
from search_text import TextIndex, normalize, relative, words

MAX_NEED = 800

# 这类字词很常见，不能单独拿来解释为什么向用户推荐一张图。
PARTICLES = set(
    """用于 可以 需要 想要 作为 平面 广告 消费 者的 消费者 这个 这款 品牌 产品
面向 人们 这种 他们 一张 让人 看到 知道 买的 想让 物品 图片 设计 做个 让大 大家 大家都
方式 用来 做张 希望 把这 潜在 引起 自己 自己的 这样 不再 购买 一个 一种 要让 让所 画面
表现 服务 推广 说明 显示 吸引 提醒 使用 商品 海报 客户 告诉 宣传 告诉大 诉大家
可以来 想把 不必 还要 可能 不可能 得出 很多 这是 有多 这双 这条 这里 这件 这种 怎么 如何 现在
东西 生活 事物 希望 不是 人的 个人 直接 有一 觉得 它的 每个 选择 那个 目的 用于 做一 做个 以来 要一""".split()
)
GENERIC = re.compile(
    r"需要|想要|希望|帮我|我要|可以|不可能|能不能|这款|这是一|宣传广告|平面广告|"
    r"用于|针对|面向|消费者|一张|一幅|一个|一种|一款|一些|很多|怎么|如何"
)
AMOUNT = re.compile(r"[零一二三四五六七八九十两几]+[件张条幅根口杯款份个种只位套家支]")
WEAK = {"需要", "商品", "产品"}
EDGE = set("的了是和让就它个你我他在想把给张都对从与被于们还也出过这那而及为")
GOOD = re.compile(r"(?:[\u3400-\u9fff]{2,}|[A-Za-z0-9]{2,})")


def tokens(text):
    return {
        word
        for word in words(GENERIC.sub(" ", text))
        if GOOD.fullmatch(word)
        and not word.isdecimal()
        and not AMOUNT.fullmatch(word)
        and word not in PARTICLES
        and not any(part in word for part in ("用于", "消费", "这款"))
        and word[0] not in EDGE
        and word[-1] not in EDGE
        and not word.startswith(("可以", "应该", "可能", "需要"))
    }


def hits(terms, target):
    """解释只列共同词组，先长后短去掉子串。"""
    out = []
    for term in sorted(terms & target, key=lambda t: (-len(t), t)):
        if not any(term in t for t in out):
            out.append(term)
    return out[:4]


def method_parts(item):
    return " ".join(item.get(field, "") for field in ("name", "why", "check", "when", "how"))


class Index:
    def __init__(self, references, items):
        self.references = {v["pic"]: v for v in references}
        self.targets = {k: tokens(method_parts(i)) for k, i in items.items()}
        self.examples = {
            k: [tokens(e["say"] + " " + e["see"]) for e in m["examples"]] for k, m in items.items()
        }
        combined = {p: r["core"] + " " + r["purpose"] for p, r in self.references.items()}
        self.reference_words = {p: tokens(text) for p, text in combined.items()}
        self.text = TextIndex(combined)
        self.cores = TextIndex({p: r["core"] for p, r in self.references.items()})
        grouped = defaultdict(list)
        for p, r in self.references.items():
            for key in r["methods"]:
                grouped[key].append(combined[p])
        self.cards = TextIndex({k: " ".join(lines) for k, lines in grouped.items()})
        self.archive_terms = {k: tokens(" ".join(lines)) for k, lines in grouped.items()}
        self.by_card = defaultdict(list)
        for p, row in self.references.items():
            for k in row["methods"]:
                self.by_card[k].append(p)

    def context(self, query, keys):
        general = self.text.scores(query)
        core = self.cores.scores(query)
        scores = {p: 0.65 * general[p] + 0.35 * core[p] for p in general.keys() | core.keys()}
        highest = Counter()
        for pic in sorted(scores, key=lambda p: (-scores[p], p)):
            row = self.references[pic]
            for m in row["methods"]:
                highest.setdefault(m, scores[pic])
        return {
            "example": relative(highest, keys),
            "similarity": scores,
            "group": relative(self.cards.scores(query), keys),
        }


@lru_cache(maxsize=1)
def resources():
    def read(name):
        return json.loads((DATA / name).read_text(encoding="utf-8"))

    library = read("../observe/library.json")
    refs = [
        {
            "pic": pid,
            "methods": ids,
            "core": library[pid]["core"],
            "purpose": library[pid]["purpose"] or "",
        }
        for pid, ids in read("references.json").items()
    ]
    return Index(refs, {m["id"]: m for m in read("items.json")})


def inputs(net, query):
    pool = [item for key, item in net.items.items() if net.status(key) == "在用"]
    rows = net.ranking(query, pool)
    keys = [v["id"] for v in rows]
    about = resources().context(query, keys)
    return rows, about


def combined(rows, context):
    """案例命中和同一方法下的整体相似度分别计入。"""
    return sorted(
        rows,
        key=lambda row: (
            -round(row["score"] + context["example"][row["id"]] + context["group"][row["id"]], 6),
            row["id"],
        ),
    )


def visible(net, query, ordered, context=None):
    """能指给读者一处原文、词表或同方法案例的线索才展示。不会把单字碰巧相同当作依据。"""
    data = resources()
    clues = tokens(query)
    plain = GENERIC.sub(" ", query)
    normalized = normalize(query).strip()
    exact = {k for k, m in net.items.items() if normalized in (normalize(k), normalize(m["name"]))}
    for row in ordered:
        key = row["id"]
        if exact and key not in exact:
            continue
        rule = [term for term in row["matches"] if term not in WEAK and term in plain]
        entry = net.items[key]
        direct = hits(clues, data.targets[key] if key in data.targets else tokens(method_parts(entry)))
        archive = hits(clues, data.archive_terms.get(key, set())) if context else []
        if not direct and entry.get("local"):
            direct = hits(clues, tokens(" ".join(e["say"] + " " + e["see"] for e in entry["examples"])))
        if not direct and len(normalized) > 1 and normalized in normalize(entry["name"]):
            direct = [normalized]
        if not (exact or rule or direct or archive):
            continue
        source = None
        if archive:
            related = [p for p in data.by_card[key] if data.reference_words[p] & set(archive)]
            if related:
                pic = min(related, key=lambda p: (-context["similarity"].get(p, 0), p))
                ref = data.references[pic]
                source = {
                    "pic": pic,
                    "core": ref["core"],
                    "purpose": ref["purpose"],
                    "words": hits(clues, data.reference_words[pic]),
                }
        example_words = data.examples.get(key, [set()])
        best = max(range(len(example_words)), key=lambda i: len(hits(clues, example_words[i])))
        yield {
            "id": key,
            "rule": rule[:4],
            "matched": direct,
            "related": source,
            "direct": bool(exact),
            "example": best,
        }


def guided(traces):
    """在列表最前保留至多两个词表明确命中的方法，其余仍按近邻组合的先后。"""
    lead = [r for r in traces if r["rule"] or r["direct"]][:2]
    picked = {t["id"] for t in lead}
    return lead + [v for v in traces if v["id"] not in picked]


def lookup(net, query, n=5, layer="", prioritize=False):
    if not isinstance(query, str) or not query.strip() or len(query.strip()) > MAX_NEED:
        raise ValueError("请写 1 至 800 字的图片需求")
    if not isinstance(layer, str) or layer not in ("", "创意", "元素", "表现"):
        raise ValueError("请选择创意、元素、表现或全部")
    if type(prioritize) is not bool:
        raise ValueError("请明确是否优先看适用词")
    if type(n) is not int or not 1 <= n <= 8:
        raise ValueError("每层选择 1 到 8 条方法")
    if re.search(r"[\ud800-\udfff\x00]", query):
        raise ValueError("需求含有无法识别的字符")
    query = " ".join(query.split())
    groups = []
    original, context = inputs(net, query)
    for label in [layer] if layer else ("创意", "元素", "表现"):
        rows = []
        if label == "创意":
            ordered = [
                v
                for v in combined(original, context)
                if net.posts[net.items[v["id"]]["post"]]["layer"] == label
            ]
        else:
            pool = [
                m
                for k, m in net.items.items()
                if net.posts[m["post"]]["layer"] == label and net.status(k) == "在用"
            ]
            ordered = net.ranking(query, pool)
        traces = list(visible(net, query, ordered, context))
        for trace in guided(traces) if prioritize else traces:
            item = net.items[trace["id"]]
            rows.append(
                {
                    **trace,
                    **{k: item[k] for k in ("name", "why", "check", "when", "not_when", "how", "post")},
                    "post_name": net.posts[item["post"]]["name"],
                }
            )
            if len(rows) >= n:
                break
        groups.append({"name": label, "methods": rows})
    return {
        "query": query,
        "groups": groups,
        "prioritize": prioritize,
        "total": sum(len(r["methods"]) for r in groups),
        "evidence": len(resources().references),
        "note": "按字词、适用表达和同方法案例检索。请先核对先问和慎用条件。旧图属于别的需求，不沿用其中的品牌、数据和功效。",
    }
