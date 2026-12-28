"""方法排序、适用条件和历史反馈。岗位及 Agent 的派工规则见 positions。"""

import hashlib
import json
import math
import re
import secrets
from collections import Counter
from pathlib import Path

from search_text import Conditions, TextIndex, normalize, relative
from storage import Store

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/think"
METHODS = ("posts", "items", "links")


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
        self.store = store or Store(DATA / "platform.sqlite3" if data is None else None)
        source = load_data() if data is None else data
        self.posts = {p["id"]: p for p in source.get("posts", ())}
        self.items = {i["id"]: i for i in source.get("items", ()) if i["post"] in self.posts}
        self.links = source.get("links", {})
        self.learned = 0
        self.reindex()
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
        """使用实际知识、独立空白记忆。"""
        return cls(store=Store())

    def reindex(self):
        self.index = TextIndex(
            {
                i["id"]: " ".join(i.get(t, "") for t in ("name", "why", "check", "when"))
                for i in self.items.values()
            }
        )

    def refresh(self):
        rows = self.store.rows(
            "SELECT rowid,body FROM learned WHERE rowid>? ORDER BY rowid", (self.learned,)
        )
        if rows:
            updated = dict(self.items)
            for row in rows:
                entry = json.loads(row["body"])
                updated[entry["id"]] = entry
                self.conditions.index[entry["id"]] = tuple(entry["terms"])
            self.items = updated
            self.reindex()
            self.learned = rows[-1]["rowid"]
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

    def ranking(self, query, items, skip=(), *, suggested=()):
        pool = [i["id"] for i in items if i["id"] not in skip]
        near = relative(self.index.scores(query), pool)
        out = []
        for key in pool:
            item = self.items[key]
            support = item.get("support", {}).get("pics", len(item.get("examples", [])))
            scores = {
                "字词": near[key],
                "适用": round(self.conditions.boost(query, key) * 1.5, 3),
                "依据": round(0.2 * math.log1p(support), 3),
                "探索": self.explore("items", key),
                "评价": self.record("items", key),
            }
            if key in suggested:
                scores["案例匹配"] = 0.8
            out.append(
                {
                    "id": key,
                    "score": round(sum(scores.values()), 3),
                    "factors": scores,
                    "matches": self.conditions.matches(query, key),
                }
            )
        return sorted(out, key=lambda row: (-row["score"], row["id"]))

    def rank(self, query, items, skip=()):
        return [self.items[r["id"]] for r in self.ranking(query, items, skip)]

    def past(self, key):
        return self.store.past(key)

    def _bump(self, kind, key, field, delta=1):
        s = self.stats[kind].setdefault(key, {})
        s[field] = s.get(field, 0) + delta
        if s[field] < 0:
            raise RuntimeError("计数不一致，已撤回本次操作")

    def _flush(self, before):
        for item, status in before.items():
            after = self.status(item)
            if after != status:
                self.store.log(
                    "知识状态", item, before=status, after=after, evidence=self.stats["items"][item]
                )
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
