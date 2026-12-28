"""同题成稿对照。使用已交稿的路径，保留写作时的分项。"""
import re

PAGE = 8
# 有的离线演练只装入匿名路径用于初始化计数，不是可以打开的成稿。
PUBLISHED = """FROM history h JOIN sessions s USING (sid,topic_key)
               WHERE h.topic_key=? AND s.phase='完成'"""


def snapshot(store, sid):
    """调用方持有本次读取的事务。先按实际记忆分组，再按历史写入的稳定次序编号。"""
    if not isinstance(sid, str) or not re.fullmatch("[a-f0-9]{32}", sid):
        raise ValueError("记录编号不正确")
    row = store.first("SELECT topic_key,created,rowid FROM history WHERE sid=?", (sid,))
    if row is None:
        return None
    counts = store.first("SELECT count(*),sum((h.created,h.rowid)<=(?,?)) " + PUBLISHED,
                         (row["created"], row["rowid"], row["topic_key"]))
    return {"total": counts[0], "number": counts[1]}


def summary(result, number, created=None):
    """只返回可供对照的文字和所用方法。不返回用户标识、请求、候选表、会话原始内容。"""
    ideas = []
    for i, idea in enumerate(result["ideas"]):
        c = idea["创意"]
        layers = {key: [{"post": post, "item": v.get("知识编号", "")} for post, v in idea[key].items()]
                  for key in ("元素", "表现")}
        ideas.append({"index": i, "post": c["岗位"].split(" ", 1)[0],
                      "item": c["知识编号"], "picture": c["画面"], "line": c["主要的一句字"],
                      "repeat": c.get("分项", {}).get("同题"), "layers": layers,
                      "good": result.get("ratings", {}).get(idea.get("编号"))})
    return {"number": number, "session": result.get("session"), "created": created,
            "topic": result["topic"], "ideas": ideas}


def timeline(runtime, sid, offset=None):
    """默认打开所点稿件所在页。页面按时间正序，追加新稿不改变已翻过的页。"""
    store = runtime.store
    with store.transaction():
        pos = snapshot(store, sid)
        if not pos:
            raise KeyError("这份稿件尚未交付画面，暂时没有可对照的记录")
        if offset is None:
            offset = (pos["number"]-1) // PAGE * PAGE
        if type(offset) is not int or not 0 <= offset < pos["total"] or offset > 999999:
            raise ValueError("对照页码超出范围")
        anchor = store.session(sid)
        page = store.rows("SELECT h.sid,h.created " + PUBLISHED +
                          " ORDER BY h.created,h.rowid LIMIT ? OFFSET ?", (anchor["key"], PAGE, offset))
        rows = [summary(runtime.flow.output(store.session(row["sid"])), n, row["created"])
                for n, row in enumerate(page, start=offset+1)]
        return {**pos, "offset": offset, "limit": PAGE, "topic": anchor["topic"], "rounds": rows}
