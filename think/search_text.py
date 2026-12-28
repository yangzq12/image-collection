"""按字词检索知识，只有倒排表和算术。中文短语在相邻二、三字相同时优先。"""

import math
import re
import unicodedata
from collections import Counter, defaultdict

_PART = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+", re.I)
_STOP = frozenset("的了是将和让就是它个这一你也我他在能想要把用做给张有让不都看对从里与上图")


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def words(text):
    for s in _PART.findall(normalize(text)):
        if s[0].isascii():
            yield s
        else:
            for i, c in enumerate(s):
                if c not in _STOP:
                    yield c
                for size in (2, 3):
                    if i + size <= len(s):
                        yield s[i : i + size]


class TextIndex:
    """BM25。预先算文档部分的权重，检索时只访问有重叠的词。"""

    def __init__(self, documents):
        table = defaultdict(list)
        lengths = {}
        for key, text in documents.items():
            counts = Counter(words(text))
            lengths[key] = sum(counts.values())
            for term, count in counts.items():
                table[term].append((key, count))
        size = len(lengths)
        avg = sum(lengths.values()) / max(1, size) or 1
        self.table = {}
        for term, hits in table.items():
            weight = 1.0 if term.isascii() else {1: 0.26, 2: 1.0, 3: 1.3}[len(term)]
            weight *= math.log((size + 1) / (len(hits) + 0.5))
            self.table[term] = [
                (k, weight * (count * 2.2) / (count + 1.2 * (0.35 + 0.65 * lengths[k] / avg)))
                for k, count in hits
            ]

    def scores(self, query):
        scores = Counter()
        for term in dict.fromkeys(words(query)):
            for key, amount in self.table.get(term, ()):
                scores[key] += amount
        return scores


def relative(scores, ids):
    """同一组候选归一化。只命中一个罕见单字时不把微弱差别放大。"""
    if not ids:
        return {}
    mean = sum(scores[k] for k in ids) / len(ids)
    sd = (sum((scores[k] - mean) ** 2 for k in ids) / len(ids)) ** 0.5
    return {k: round(max(-2, min(2, (scores[k] - mean) / max(sd, 1.5))), 3) for k in ids}


class Conditions:
    """关联表达是弱线索，单个字只占短语的一小部分，不按商品类别设分支。"""

    def __init__(self):
        from pathlib import Path

        lines = (Path(__file__).parent / "conditions.tsv").read_text().splitlines()
        self.index = {}
        for line in lines[1:]:
            key, *terms = line.split()
            if not terms or key in self.index:
                raise ValueError(f"检索词表有误 {key}")
            self.index[key] = tuple(dict.fromkeys(terms))

    def matches(self, text, key):
        # 单字在「特别轻」「轻，」里是独立的性质，在「年轻人」里不是。
        def visible(term):
            if len(term) > 1:
                return term in text
            return term in text and re.search(
                rf"(?:很|特别|非常|格外|十分|极|好|较|更|超|够|真|多|这么|那么){term}|{term}(?:[，。！？、,.!？?；\s]|得|到|极了|$)",
                text,
            )

        return [term for term in self.index.get(key, ()) if visible(term)]

    def boost(self, text, key):
        matches = self.matches(text, key)
        if not matches:
            return 0
        strong = sum(len(t) >= 2 for t in matches)
        if strong:
            return min(1.5, 1.0 + 0.25 * (strong - 1))
        return 1.15
