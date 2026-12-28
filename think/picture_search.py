"""用图片观察支持检索。受众、媒介与卖点分开计分，保留实际命中的原文。"""

import re
from collections import Counter, defaultdict

from lookup_rank import GENERIC, hits, tokens
from search_text import normalize

# 长需求中的受众是背景信息。单独搜索这类词仍然可以命中。
AUDIENCE = re.compile(
    r"(?:受众|目标人群|目标用户)(?:是|为|[:：])?[^，。；、,\n]{1,25}|"
    r"(?:给|为|面向|针对)[^，。,；\n]{0,17}?(?:人|者|族|学生|儿童|家长|孩子|朋友|家庭|群体)"
    r"(?=的|做|设计|创作|画|制作|推广|宣传|[，。,\s]|$)"
)
MEDIA = re.compile(
    r"想做|想找|做一|主打|体现|突出|强调|面向|表现|展示|"
    r"的|商品详情页|平面广告|海报|广告|图片|设计|产品|商品|宣传|推广|受众"
)


# 只处理明确禁止展示的内容。保留“不要酒驾”“无糖”等主题本身。
EXCLUDE = re.compile(
    r"(?:请)?(?:不要|不需要|避免|禁止|不想|请勿|不能|不希望)(?:再)?"
    r"(?:出现|使用|显示|看到|展示|放入|添加|放上|带有|加入|包含|涉及|写上)"
    r"([^，。；,;！!？?\n]{1,40})"
)
FILLER = re.compile(r"想找|关于|一张|一幅|让人|画面|有一|想做|创意图|设计图")
LOOSE = {"没有", "需要", "选择", "商品", "产品", "一个", "使用", "内容", "画面", "品牌", "创意"}


def split_query(query):
    raw = normalize(query)
    excluded = []

    def constraint(match):
        phrase = match[1]
        for v in re.split(r"、|以及|或者|或|和|与|\s+", phrase):
            if not v:
                continue
            excluded.append(v)
        return " "

    positive = EXCLUDE.sub(constraint, raw).strip(" ，。；,")
    return positive, tuple(excluded)


def focus(text):
    main = MEDIA.sub(" ", GENERIC.sub(" ", AUDIENCE.sub(" ", text)))
    return main if tokens(main) else text


def match_methods(catalog, query, pictures, layer):
    """先看适用场景与靠前的真实案例，类别相同的历史资料只作补充。"""
    positive, excluded = split_query(query)
    if not positive:
        return {}
    main = FILLER.sub(" ", focus(positive)).strip() or positive
    ranked = catalog.rt.find_methods(main[:800], 8, layer, True)
    terms = catalog.net.conditions.index
    frequency = Counter(w for group in terms.values() for w in group)
    scores = {}
    clues = {}
    for group in ranked["groups"]:
        for i, row in enumerate(group["methods"]):
            key = row["id"]
            rule = [t for t in row["rule"] if t not in LOOSE and not (t == "一次" and "一次性" in main)]
            direct = [t for t in row["matched"] if t not in LOOSE]
            related = (row["related"] or {}).get("words", [])
            if row["direct"]:
                weight = 100
            elif rule:
                weight = 7 + max(4 / max(1, frequency[t]) for t in rule) + min(3, len(rule) - 1) * 1.8
            elif direct:
                weight = 4 + min(3, len(direct) - 1)
            elif related:
                weight = 1
            else:
                continue
            scores[key] = weight + 1 / (i + 1)
            clues[key] = rule or direct or related
    # 同一系列图片多次出现不会把方法反复加权。线索必须出自真实匹配的参考图。
    seen = set()
    for position, picture in enumerate(pictures[:7]):
        matched = picture.get("matched", [])
        if not matched:
            continue
        for key in picture["methods"]:
            if key in seen:
                continue
            seen.add(key)
            weight = (10 if position == 0 else 7 / (position**0.65)) + min(2, len(matched) - 1) * 1.2
            if scores.get(key, 0) <= 2:
                clues[key] = matched
            scores[key] = scores.get(key, 0) + weight
    return {
        key: clues[key]
        for key in sorted(scores, key=lambda k: (-scores[k], k))
        if not any(word in catalog.method_docs.get(key, "") for word in excluded)
    }


# 只扩展可用素材表现的感受。返回的命中词仍然取自观察原文。
ASSOCIATIONS = (
    ("很轻", "轻盈", "轻量", "轻巧", "轻便"),
    ("清凉", "冰凉", "冰爽", "凉爽", "冰镇"),
    ("柔软", "软绵", "松软", "柔和"),
    ("舒适", "舒服", "舒心"),
    ("安静", "静音", "无声", "宁静"),
    ("明亮", "明快", "透亮"),
    ("迅速", "高速", "飞快", "速度", "快速"),
    ("温馨", "温暖", "暖意", "暖和"),
    ("简约", "简洁", "极简", "简明"),
    ("对比", "对照", "反差"),
    ("丝滑", "顺滑", "柔滑"),
    ("便携", "随身", "携带"),
)


def phrases(text, matched, document):
    """把重叠的两三个字接回短语，合并后的短语也必须在原文中出现。"""
    words = hits(matched, matched)
    result = []
    for word in words:
        for n, other in enumerate(result):
            if word in other:
                break
            for a, b in ((word, other), (other, word)):
                overlap = 2 if a[-2:] == b[:2] else 1 if a[-1] == b[0] else 0
                joined = a + b[overlap:]
                if overlap and joined in text and joined in document:
                    result[n] = joined
                    break
            else:
                continue
            break
        else:
            result.append(word)
    return result[:3]


def rank(catalog, keys, query, priority):
    full, excluded = split_query(query)
    if not full:
        return [], {}
    main = focus(full)
    parts = tokens(main)
    scores = catalog.index.scores(main)
    for key in catalog.note_docs:
        scores.pop(key, None)
    scores.update(catalog.note_index.scores(main))
    related = [group for group in ASSOCIATIONS if parts.intersection(group)]
    modifiers = {term for group in related for term in group}
    shared = defaultdict(set)
    for part in parts:
        for index in (catalog.index, catalog.note_index):
            for key, _ in index.table.get(part, ()):
                if index is catalog.note_index or key not in catalog.note_docs:
                    shared[key].add(part)

    ranked = []
    excerpts = {}
    for key in keys:
        doc = catalog.note_docs[key] if key in catalog.note_docs else catalog.docs[key]
        primary = catalog.primary[key]
        if excluded and any(word in doc for word in excluded):
            continue
        exact = full in doc or full == key
        if not exact and key not in shared and not related:
            continue
        terms = [full] if exact else phrases(main, shared.get(key, set()), doc)
        neighbors = []
        if not exact:
            for group in related:
                if any(word in shared.get(key, ()) for word in group):
                    continue
                match = next((word for word in group if word in doc), None)
                if match:
                    neighbors.append(match)
        if not terms and not neighbors:
            continue
        excerpts[key] = (terms + neighbors)[:3]
        raw = scores[key]
        score = 48 * raw / (raw + 28)
        if related and any(t not in modifiers for t in terms):
            score += 12
        if neighbors:
            score += 7 + (5 if any(word in primary for word in neighbors) else 0)
        if not terms:
            score *= 0.3
        if exact:
            score += 1000
        if full == key:
            score += 2000
        # 命中两个分别有证据的词比单个词出现许多次更有价值。
        score += 12 * max(0, len(terms) - 1)
        score += sum(14 if w in primary else 0 for w in terms)
        if full in normalize(catalog.rows[key]["title"]):
            score += 16
        ranked.append((key, score))
    ranked.sort(key=lambda pair: (-pair[1], priority(pair[0])))
    # 同题系列中先展示一张，保留其他画面供继续浏览。
    order, later, seen = [], [], set()
    for key, _ in ranked:
        label = normalize(catalog.rows[key]["title"]).strip()
        (later if label and label in seen else order).append(key)
        seen.add(label)
    return order + later, excerpts
