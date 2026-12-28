"""为资料整理岗找真实参考。优先查主体，另外保留有原文可对照的构图和动作。"""

import re

from lookup_rank import hits, tokens
from search_text import normalize

# 任务的形式不等于画面的主角。保留“保护膜”“包装盒”“手工皂”等完整名称。
_CONTEXT = re.compile(
    r"新品上市|新品发布会?|新品|上市|新款|上新|促销|限量|发售|开售|开张|开业|"
    r"购买指南|租赁|出租|包装升级|升级|包装(?![纸盒袋箱机])|推广|广告|展示|宣传|优惠|预售|"
    r"开放日|体验课?|试用|手工制作|制作|手作|改造|招募|活动|招新|报名|"
    r"分享会?|交流会?|交换会?|行动|保护(?=活动|行动|$)|捐赠|课堂|招收|招生|展览|征集|比赛|大赛|"
    r"产品|商品|设计|系列|海报|主体|特写|画面|主题|创意"
)


def _object_titles(catalog, focus, related):
    # 三条独立线索都指向一个字时，只接受标题中有量词和词界的完整实物。
    # 例如“旧书、递书、书墙”可以返回“一摞书”，不能凭一个“书”推荐“书包”。
    if len(related) < 2:
        return []
    roots = set(focus).intersection(*related)
    nouns = "".join(sorted(c for c in roots if "\u4e00" <= c <= "\u9fff"))
    if not nouns:
        return []
    pattern = re.compile(
        r"[一两二三几][本张摞叠束支盒双把块串只颗朵个袋杯瓶罐包辆顶件条盆盘卷堆]["
        + nouns
        + r"](?=的|[，。！？、\s]|$)"
    )
    with catalog.lock:
        return [
            {**row, "matched": [m[0]], "link": "相关"}
            for row in catalog.rows.values()
            if (m := pattern.search(row["title"]))
        ]


def references(catalog, hints, subject):
    head, *other = (_CONTEXT.sub(" ", normalize(x)).strip() for x in hints)
    background = _CONTEXT.sub(" ", normalize(subject))
    primary = [t for t in head.split() if len(t) >= 2]
    focus = " ".join(primary)
    mixed = " ".join([focus, *other]).strip()
    candidates = {}
    # 分开召回，避免热门场景挤走确切的品类。词组须能在标题或原文中核对。
    for query in dict.fromkeys((focus, mixed)):
        if not query:
            continue
        for row in catalog.search(query, limit=18)["pictures"]:
            key = row["id"]
            prev = candidates.get(key, {})
            words = set(row.get("matched", ())) | set(prev.get("matched", ()))
            item = {**row, **prev}
            item["matched"] = hits(words, words)
            candidates[key] = item

    common = tokens(focus) & tokens(background)
    subject_terms = tokens(focus + " " + background)
    hints_terms = tokens(mixed)
    direct, fallback, indirect = [], [], []
    for item in candidates.values():
        title = normalize(item["title"])
        clues = item["matched"]
        # “自行车维修”在描述中完整命中时，仍需看标题中是否也有“自行车”。
        matched = tokens(title) & subject_terms & hints_terms
        found = matched | {t for t in clues if t in title and (t in focus or t in background)}
        anchors = hits(found, found)
        # 受众或形容词（如“儿童玩具”的“儿童”、“折叠雨伞”的“折叠”）
        # 不能盖过主题和主查询中共同指向的对象。
        main = [t for t in anchors if t in focus]
        shared = [t for t in main if t in background]
        support = [t for t in clues if any(t in h for h in other)]
        topic = [t for t in clues if t in focus or t in background]
        literal = any(t in title for t in primary)
        named = any(t in background for t in anchors)
        excerpt = normalize(item.get("excerpt", ""))
        visible = [t for t in clues if t in title or t in excerpt]
        if anchors:
            # 标题列出实物，原文还说了同一个动作（例如修车和维修），两条证据相互支持。
            extra = any(t in excerpt and set(t).isdisjoint("".join(anchors)) for t in common)
            score = (
                literal,
                bool(shared),
                named,
                max(map(len, main), default=0),
                len(anchors),
                max((-focus.index(t) for t in main), default=0),
                extra,
                sum(t in clues for t in anchors),
                len(support),
                bool(item["methods"]),
            )
            group = direct if literal or shared or not common else fallback
            names = (anchors + [t for t in visible if t not in anchors and t in title])[:3]
            group.append((score, {**item, "matched": names, "link": "标题"}))
            continue
        grouped = len(visible) > 1 and (topic or all(t in excerpt for t in visible))
        specific = any(len(t) >= 3 and (t in topic or t in other) for t in visible)
        if specific or grouped:
            near = any(set(t).intersection(focus) and t in title for t in tokens(" ".join(support)))
            score = (bool(topic), near, len(topic), len(support), bool(item["methods"]))
            indirect.append((score, {**item, "matched": visible, "link": "画面"}))

    def ordered(rows):
        return [item for _, item in sorted(rows, key=lambda r: r[0], reverse=True)]

    same = ordered(direct) or _object_titles(catalog, focus, other) or ordered(fallback)
    cross = ordered(indirect)
    return same[:2] + cross[:1] + same[2:] + cross[1:]
