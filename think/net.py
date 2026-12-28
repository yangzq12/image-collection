"""按题、知识、连接和已走过的路径挑选岗位。选择和反馈均不调用模型。"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import sys

from storage import Store

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from search_text import Conditions, TextIndex, normalize, relative

DATA = ROOT / "data/think"
LAYERS = ("创意", "元素", "表现")
SHORT = {"创意": 3, "元素": 2, "表现": 2}
METHODS = ("posts", "items", "links")
DIRECT = (
    "让人第一眼找到最需要的结果，再核对适用条件。",
    "沿着读者实际使用的顺序展开，先交代入口，最后给下一步动作。",
    "把最容易混淆的两项或两个状态并排对照，差异放在同一视线上。",
    "在读者手里的实物、表单或实际场所上直接指认关键信息，让人对着看就能做。",
    "以读者要做的一个选择为入口，按题目已有的条件分岔，沿线找到各自的答案。",
    "找出最容易漏掉的一个检查动作，画出读者在完成前亲自核对、发现并纠正疏漏的过程。",
)


def topic_key(text):
    """常用标点、全半角和空白不影响记忆，1.5 与 15 等事实保持不同。"""
    s = re.sub(r"""[\s、,;!?"'“”‘’。()]+""", "", normalize(text))
    s = re.sub(r"(?<!\d)[.:]|[.:](?!\d)", "", s)
    return hashlib.sha256(s.encode()).hexdigest()[:32]


def layer_code(post):
    return "D" if post == "X" else post[0]


def load_data():
    return {name: json.loads((DATA / (name + ".json")).read_text()) for name in METHODS}


def participants(path):
    """使用、评价和改票的计数对象完全相同。"""
    elements = path.get("元素", [])
    looks = path.get("表现", [])
    for post in [path["post"], *elements, *looks]:
        yield "posts", post
    for key in dict.fromkeys(path.get("used_items", ())):
        yield "items", key
    for post in elements + looks:
        yield "links", path["post"] + ">" + post
    for a in elements:
        for b in looks:
            yield "links", a + ">" + b


class Net:
    def __init__(self, data=None, *, store=None):
        # 明确传入数据即独立试验，空集合也不能意外读到正式运行的评价和历史。
        self.store = store or Store(DATA / "state.sqlite3" if data is None else None)
        source = load_data() if data is None else data
        self.posts = {p["id"]: p for p in source.get("posts", ())}
        self.items = {i["id"]: i for i in source.get("items", ()) if i["post"] in self.posts}
        self.links = source.get("links", {})
        self.index = TextIndex({i["id"]: " ".join(i.get(t, "") for t in ("name", "why", "check", "when"))
                                for i in self.items.values()})
        self.conditions = Conditions()
        self._row, self._col, self._all = Counter(), Counter(), Counter()
        for key, link in self.links.items():
            a, b = key.split(">")
            n = link.get("prior", 0)
            # 创意到元素、创意到表现、元素到表现有三个不同的样本总数。
            self._row[a, b[0]] += n
            self._col[layer_code(a), b] += n
            self._all[layer_code(a), b[0]] += n
        with self.store.transaction():
            if source.get("stats") and self.store.get("stats") is None:
                self.store.set("stats", source["stats"])
            for key, rows in source.get("history", {}).items():
                for n, h in enumerate(rows):
                    self.store.add_paths(f"seed-{key}-{n}", key, h["paths"])
            self.refresh()

    @classmethod
    def isolated(cls):
        """使用实际知识、独立空白记忆。用于开发题、考试和演示。"""
        return cls(store=Store())

    def refresh(self):
        self.stats = self.store.get("stats", {})
        for k in METHODS:
            self.stats.setdefault(k, {})
        self.overrides = self.store.get("overrides", {})

    def status(self, key):
        """停用条目仍可在旧会话中查阅、评分和恢复。"""
        item = self.items[key]
        if item.get("status", "在用") != "在用":
            return item["status"]
        if key in self.overrides:
            return self.overrides[key]
        s = self.stats["items"].get(key, {})
        if s.get("judged", 0) >= 6 and s.get("won", 0) * 10 < s["judged"] * 3:
            return "停用·评价"
        if s.get("checked", 0) >= 8 and not s.get("used"):
            return "停用·条件"
        return "在用"

    def override(self, key, status, reason):
        """管理员可手动撤销自动停用。保留原始战绩和操作依据。"""
        if key not in self.items or status not in ("在用", "停用·人工", None) or not reason.strip():
            raise ValueError("请核对知识、状态及依据")
        with self.store.transaction():
            self.refresh()
            before = self.status(key)
            if status is None:
                self.overrides.pop(key, None)
            else:
                self.overrides[key] = status
            self.store.set("overrides", self.overrides)
            self.store.log("调整状态", key, before=before, after=self.status(key), reason=reason)

    def of(self, post):
        return [i for i in self.items.values() if i["post"] == post and self.status(i["id"]) == "在用"]

    def on(self, layer):
        return [p for p in self.posts.values() if p["layer"] == layer
                and p.get("state", "在岗") == "在岗" and self.of(p["id"])]

    def used(self, kind, key):
        return self.stats[kind].get(key, {}).get("used", 0)

    def explore(self, kind, key):
        return round(0.3 / math.sqrt(1 + self.used(kind, key)), 3)

    def record(self, kind, key):
        s = self.stats[kind].get(key, {})
        return round((s.get("won", 0) - s.get("lost", 0)) / (s.get("judged", 0) + 4), 3)

    def link(self, a, b):
        key = f"{a}>{b}"
        n = self.links.get(key, {}).get("prior", 0)
        prior = 0.0
        total = self._all[layer_code(a), b[0]]
        if total:
            expect = self._row[a, b[0]] * self._col[layer_code(a), b] / total
            prior = max(-1.0, min(1.0, math.log2((n + 1) / (expect + 1))))
        # 先验相当于 8 个实战判断。实战样本增多后，逐步让评判接管排序。
        count = self.stats["links"].get(key, {}).get("judged", 0)
        return round((prior * 8 + self.record("links", key) * count) / (8 + count), 3)

    def ranking(self, query, items, skip=()):
        pool = [i["id"] for i in items if i["id"] not in skip]
        near = relative(self.index.scores(query), pool)
        out = []
        for key in pool:
            item = self.items[key]
            support = item.get("support", {}).get("pics", len(item.get("examples", [])))
            scores = {"字词": near[key], "适用": round(self.conditions.boost(query, key) * 1.5, 3),
                      "依据": round(0.2 * math.log1p(support), 3), "探索": self.explore("items", key),
                      "评价": self.record("items", key)}
            out.append({"id": key, "score": round(sum(scores.values()), 3), "factors": scores,
                        "matches": self.conditions.matches(query, key)})
        return sorted(out, key=lambda row: (-row["score"], row["id"]))

    def rank(self, query, items, skip=()):
        return [self.items[r["id"]] for r in self.ranking(query, items, skip)]

    def past(self, key):
        return self.store.past(key)

    def creative(self, read, n, key):
        past = self.past(key)
        if read.get("plain"):
            used = {p.get("focus") for p in past if p["post"] == "X"}
            return [{"post": "X", "items": [], "focus": base, "why": ["只需把信息交代清楚。", base]}
                    for base in DIRECT if base not in used][:n]
        uses = Counter(p["post"] for p in past)
        fit = {f["post"]: f for f in read.get("fit", [])}
        query = " ".join(read.get(k, "") for k in ("subject", "message", "hard"))
        cands = []
        for p in self.on("创意"):
            pid = p["id"]
            f = fit.get(pid, {})
            if f.get("score", 0) < 1:
                continue
            skip = {h.get("item") for h in past if h["post"] == pid}
            ranks = self.ranking(query, self.of(pid), skip)
            if not ranks:
                continue
            factors = {"对口": f["score"], "探索": self.explore("posts", pid),
                       "评价": self.record("posts", pid), "同题": -0.5 * uses[pid]}
            why = [f["why"]]
            if uses[pid]:
                why.append(f"同题已用过{uses[pid]}次，这次换一组知识。")
                # 之前过不了「先问」的候选先让位。未采用不等于停用，其他题仍按原规则选。
                checked = {i for h in past if h["post"] == pid for i in h.get("checked", ())}
                for row in ranks:
                    if row["id"] in checked:
                        row["factors"]["同题已查"] = -2
                        row["score"] = round(row["score"] - 2, 3)
                ranks.sort(key=lambda row: (-row["score"], row["id"]))
            free = None not in skip and "" not in skip
            if not free:
                factors["同题无适用知识"] = -1.2
                why.append("上次没有合用的知识，已经凭岗位判断写过一次，优先尝试其他对口岗位。")
            cands.append({"post": pid, "score": round(sum(factors.values()), 3), "factors": factors,
                          "candidates": ranks, "why": why, "allow_free": free})
        cands.sort(key=lambda c: (-c["score"], c["post"]))
        paths = []
        # 有多个岗位时优先不同来路。只有一个对口岗位时，换一组知识再看能否成立。
        size = SHORT["创意"]
        for start in range(0, size * n, size):
            for c in cands:
                if start and c["factors"]["对口"] < 2:
                    continue
                rows = c["candidates"][start:start + size]
                if rows:
                    why = c["why"] + (["同一岗位另选未用的知识。"] if start else [])
                    paths.append({**c, "items": [r["id"] for r in rows], "candidates": rows, "why": why})
                    if len(paths) == n:
                        return paths
        return paths

    def lower(self, layer, upstream, needs, query, key, creative, siblings=()):
        past = [p for p in self.past(key) if p["post"] == creative]
        used = Counter(e for p in past for e in p.get(layer, []))
        used_items = {i for p in past for i in p.get("used_items", [])}
        sib = Counter(siblings)
        choices = []
        for post in self.on(layer):
            pid = post["id"]
            named = pid in needs
            links = {u: self.link(u, pid) for u in upstream}
            best = max(links.values(), default=0)
            factors = {"点名": 2 if named else 0, "配合": best, "探索": self.explore("posts", pid),
                       "评价": self.record("posts", pid), "同题": -0.5 * used[pid], "同轮": -0.3 * sib[pid]}
            why = []
            if named:
                why.append(needs[pid])
            if best > 0.3:
                u = max(links, key=links.get)
                n = self.links.get(f"{u}>{pid}", {}).get("prior", 0)
                if n:
                    why.append(f"与{self.posts.get(u, {}).get('name', '直说')}在已有样本中一起出现{n}次。")
                else:
                    why.append("近期评价支持这对搭配。")
            if used[pid]:
                why.append("同题已配过这个岗位，优先尝试其他做法。")
            choices.append({"post": pid, "factors": factors, "score": round(sum(factors.values()), 3),
                            "why": why or ["综合搭配、历史用量和评价，这个岗位得分最高。"]})
        ordered = sorted(choices, key=lambda r: (-r["score"], r["post"]))
        out = []
        for row in ordered:
            if out and not row["factors"]["点名"] and row["factors"]["配合"] <= 0.3:
                continue
            ranks = self.ranking(query, self.of(row["post"]))
            ranks.sort(key=lambda r: r["id"] in used_items)
            rows = ranks[:SHORT[layer]]
            out.append({**row, "items": [r["id"] for r in rows], "candidates": rows})
            if len(out) == 2:
                break
        return out

    def _bump(self, kind, key, field, delta=1):
        s = self.stats[kind].setdefault(key, {})
        s[field] = s.get(field, 0) + delta
        if s[field] < 0:
            raise RuntimeError("计数不一致，已撤回本次操作")

    def _flush(self, before):
        for item, status in before.items():
            after = self.status(item)
            if after != status:
                self.store.log("知识状态", item, before=status, after=after,
                               evidence=self.stats["items"][item])
        self.store.set("stats", self.stats)

    def remember(self, key, topic, paths, sid=None):
        with self.store.transaction():
            if not self.store.add_paths(sid or secrets.token_hex(16), key, paths):
                return False
            self.refresh()
            before = {i: self.status(i) for p in paths for i in p.get("checked", []) if i in self.items}
            for path in paths:
                for kind, item in participants(path):
                    self._bump(kind, item, "used")
                for item in set(path.get("checked", [])):
                    self._bump("items", item, "checked")
            self._flush(before)
            return True

    def credit(self, path, won, *, idea=None):
        """同一条思路只有一票，可改票或传 None 撤销。未给 idea 的用法仅供离线试验。"""
        if won is not None and type(won) is not bool:
            raise ValueError("评价必须是布尔值或空值")
        with self.store.transaction():
            self.refresh()
            old = self.store.vote(idea) if idea else None
            if old is won:
                return False
            before = {i: self.status(i) for i in path.get("used_items", []) if i in self.items}
            for kind, item in participants(path):
                for vote, delta in ((old, -1), (won, 1)):
                    if vote is not None:
                        self._bump(kind, item, "won" if vote else "lost", delta)
                        self._bump(kind, item, "judged", delta)
            if idea:
                self.store.rate(idea, won)
                self.store.log("反馈", idea, before=old, after=won)
            self._flush(before)
            return True
