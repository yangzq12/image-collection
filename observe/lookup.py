"""第一代检索。只用字词倒排表和已归纳的知识，不依赖渠道或本地模型。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from search_text import Conditions, TextIndex, relative

OUT = ROOT / "data/observe"
NOW = "library.json", "cards.json"
CHECKS = ROOT / "data/think/seed/principles.json"
PLAIN = re.compile(r"尺码表|对照表|价目表|时刻表|排班表|课程表|参数表|步骤图|(?:放假|停水|营业时间|搬迁)通知|(?:只|仅)(?:需|要)?(?:列出|写上|标明)")


class Library:
    """按使用条件和真实案例两部分查找，仍输出原来的做法卡和图片编号。"""
    def __init__(self, recs, cards=None):
        self.recs = {p: r for p, r in recs.items() if r.get("idea")}
        self.ids = list(self.recs)
        self.all = cards or []
        self.of = [[p for p in c["cases"] if p in self.recs] for c in self.all]
        self.cores = TextIndex({p: r["core"] + " " + " ".join(r.get("also") or []) for p, r in self.recs.items()})
        self.whens = TextIndex({i: f"{c['name']} {c['when']} {c['how']}" for i, c in enumerate(self.all)})
        self.conditions = Conditions()
        self.checks = json.loads(CHECKS.read_text()) if CHECKS.exists() else {}

    def cards(self, need, most=None, cases=0, pick=None):
        near = self.cores.scores(need)
        if pick is None:
            ids = range(len(self.all))
            best = relative({i: max((near[p] for p in self.of[i]), default=0) for i in ids}, ids)
            use = relative(self.whens.scores(need), ids)
            def score(i):
                key = "C" + self.all[i]["id"][1:]
                return best[i] + use[i] + 3 * self.conditions.boost(need, key)
            pick = sorted(ids, key=lambda i: (-score(i), i))
        return [{**self.all[i], **({"near": sorted(self.of[i], key=lambda p: -near[p])[:cases]} if cases else {})}
                for i in pick[:most]]

    def answer(self, need, most=12, rules=None):
        if not need.strip() or PLAIN.search(need):
            return {"难处": "", "办法": []}
        cards = self.cards(need, most, cases=3)
        ways = []
        for i, card in enumerate(cards, 1):
            ex = [f"{self.recs[p]['core'].rstrip('。')} → {self.recs[p]['idea']}" for p in card["near"]]
            ways.append({"编号": i, **{k: card[k] for k in ("name", "when", "how")},
                         "examples": ex, "near": card["near"]})
        cid = "C" + cards[0]["id"][1:] if cards else ""
        check = self.checks.get(cid, {}).get("check", "")
        return {"难处": "先想一想，" + check if check else "", "办法": ways}


def plain(answer):
    """给写提示词的智能体时剔除图片路径。"""
    return {**answer, "办法": [{k: v for k, v in x.items() if k != "near"} for x in answer["办法"]]}
