"""从一条已交稿制作修订校样。只做原文比对与排版，不写会话或调用写手。"""

import re
import unicodedata

from preflight import with_checks
from quality import rendering

RATIOS = ("", "1:1", "2:3", "3:4", "4:5", "9:16", "3:2", "4:3", "5:4", "16:9")
_QUOTED = re.compile(
    r'「([^」\n]{1,1000})」|“([^”\n]{1,1000})”|『([^』\n]{1,1000})』|"([^"\n]{1,1000})"'
)
_TITLE = re.compile(
    r"(?<![副小分])(?:主标题|标题|主文案|主句|大标题|大字)(?:是|写作|写|改为|改成|用)?[：:\s]*$"
)
_RATIO = re.compile(r"(?<![\d.:：])(?:" + "|".join(RATIOS[1:]) + r")(?![\d:：])")
_DIRECTION = re.compile(r"(?:横|竖)(?:版|幅|向海报|屏画面)|正方形(?:画面|海报|构图|主图)")


def fields(idea):
    rows = {"picture": ("画面", idea["创意"]["画面"]), "line": ("主文案", idea["创意"]["主要的一句字"])}
    for layer in ("元素", "表现"):
        for code, slot in idea[layer].items():
            rows[code] = (slot["岗位"], slot["决定"])
    return rows


def _key(value):
    # 仅用于提醒。逐字替换只接受完整、带引号的引用或「标题：」后的原句。
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"""[\s「」“”『』"'／/，,。！？!?.、:：;；|]+""", "", value)


def _note(title, hits, advice):
    return {"title": title, "quotes": hits[:6], "more": max(0, len(hits) - 6), "advice": advice}


def _titles(previous, after):
    old, new = previous.strip(), after["line"][1].strip()
    stale, multi = [], []
    old_key, new_key = _key(old), _key(new)
    for key, (label, text) in after.items():
        if key == "line":
            continue
        changes = []
        for match in _QUOTED.finditer(text):
            start, end = match.span(match.lastindex)
            excerpt = text[start:end]
            headline = _TITLE.search(text[max(0, start - 25) : start - 1])
            # 「主句分两行写」等需要使用者重新决定断行位置。
            if old and old != new and excerpt == old and (headline or len(old_key) >= 4):
                changes.append((start, end))
            elif headline and _key(excerpt) != new_key and (not new_key or _key(excerpt) not in new_key):
                multi.append({"field": label, "text": excerpt[:120]})
        if old and old != new and not changes:
            for hit in re.finditer(re.escape(old), text):
                if _TITLE.search(text[max(0, hit.start() - 24) : hit.start()]) and (
                    hit.end() == len(text)
                    or old.endswith(("。", "！", "？", "!", "?"))
                    or text[hit.end()] in "，。；; \n"
                ):
                    changes.append(hit.span())
        if changes:
            stale.append({"field": label, "text": old[:120]})
        elif (
            old != new
            and old_key
            and not (new_key and new_key in _key(text))
            and (
                (len(old_key) >= 4 and old_key in _key(text))
                or (
                    key == "P5"
                    and re.search(
                        "字形|字样|笔画|主句|标题|分.行|偏旁|部首|撇|捺|起笔|收笔|横折|竖钩", text
                    )
                )
            )
        ):
            stale.append({"field": label, "text": text[:120]})
    notes = []
    if stale:
        notes.append(
            _note(
                "标题改动后再看这里",
                stale,
                "逐处核对旧句、断行和字形。清空主文案后，仍需处理画面里明确指定的文字。",
            )
        )
    if multi:
        notes.append(
            _note("核对标题写法", multi, "有些标作标题的字与主文案不一致。请确认每处需要上版的文字。")
        )
    return notes


def _orientation(ratio):
    w, h = (int(i) for i in ratio.split(":"))
    return "横" if w > h else "竖" if w < h else "正"


def _dimensions(ratio, topic, values):
    if not ratio:
        return []
    hits = []
    for name, text in [("原始需求", topic), *values.values()]:
        s = unicodedata.normalize("NFKC", text)
        for m in _RATIO.finditer(s):
            if m.group() != ratio:
                hits.append({"field": name, "text": m.group()})
        for m in _DIRECTION.finditer(text):
            if _orientation(ratio) != m.group()[0]:
                hits.append({"field": name, "text": m.group()})
    if hits:
        return [
            _note(
                "再核对画幅",
                hits,
                "当前画幅为 "
                + ratio
                + "，原文另有比例或朝向。确认它说的是整张图、局部物件，还是别的信息。",
            )
        ]
    return []


def proof(topic, idea, ratio, previous_line):
    """校对编辑器当前内容。标题沿用上次已保存的文字作为比较基准。"""
    values = fields(idea)
    notes = _titles(previous_line, values) + _dimensions(ratio, topic, values)
    draft = with_checks({"topic": topic, "ideas": [idea]})["preflight"]["drafts"][0]
    prompt = rendering(topic, idea)
    if ratio:
        prompt = "成图画幅　" + ratio + "。\n" + prompt
    return {"prompt": prompt, "notes": notes + draft["notes"]}
