"""复查线上采纳、知识停用和岗位搭配。只有本机明确的管理命令可以调整状态。"""

import argparse
import copy
import json
import os
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from net import DATA, Net, Store, participants

ACTIONS = {"pause": "停用·人工", "resume": "在用", "auto": None}


def links(net):
    """曾在图中同现或在实际任务里搭配过的岗位对，保留两个来源的独立计数。"""
    rows = {}
    for key in sorted(net.links.keys() | net.stats["links"].keys()):
        a, b = key.split(">")
        if (a not in net.posts and a != "X") or b not in net.posts:
            continue
        counts = net.stats["links"].get(key, {})
        old = net.links.get(key, {})
        if not old.get("prior") and not counts.get("used") and not counts.get("judged"):
            continue
        rows[key] = {
            "prior": 0,
            "learn": 0,
            "labels": 0,
            **old,
            "score": net.link(a, b),
            **{k: counts.get(k, 0) for k in ("used", "judged", "won", "lost")},
        }
    return rows


def inventory(net):
    """不改动正式网络。移除人工覆盖的副本用于预览恢复自动规则后的状态。"""
    automatic = copy.copy(net)
    automatic.overrides = {}
    out = {}
    for key, item in net.items.items():
        counts = net.stats["items"].get(key, {})
        tally = {k: counts.get(k, 0) for k in ("checked", "used", "judged", "won", "lost")}
        out[key] = {
            "id": key,
            "name": item["name"],
            "post": item["post"],
            **tally,
            "status": net.status(key),
            "automatic": automatic.status(key),
            "manual": key in net.overrides,
        }
    return out


def changes(store, key=None, limit=20, *, details=False):
    """查询知识状态变化，不把反馈票、会话号、私密管理理由发给网页。"""
    query = "SELECT * FROM audit WHERE event IN ('调整状态','知识状态')"
    args = []
    if key is not None:
        query += " AND subject=?"
        args.append(key)
    rows = store.rows(query + " ORDER BY id DESC LIMIT ?", (*args, limit))
    out = []
    for row in rows:
        change = json.loads(row["change"])
        if not details:
            change = {k: change[k] for k in ("before", "after") if k in change}
        out.append(
            {
                "id": row["id"],
                "created": row["created"],
                "event": row["event"],
                "subject": row["subject"],
                "change": change,
            }
        )
    return out


def action(net, op, key, reason):
    if op not in ACTIONS or key not in net.items:
        raise ValueError("请核对操作和知识编号")
    if net.items[key].get("status", "在用") != "在用":
        raise ValueError("原始资料尚未达到入库条件，不能用管理命令转为在用")
    if (
        not isinstance(reason, str)
        or not 1 <= len(reason.strip()) <= 300
        or any(unicodedata.category(c).startswith("C") for c in reason)
    ):
        raise ValueError("调整依据应为一行 1–300 字的文字")
    with net.store.transaction():
        net.refresh()
        if net.overrides.get(key) == ACTIONS[op]:
            return False
        net.override(key, ACTIONS[op], reason.strip())
        return True


def recount(net):
    """从已交稿路径和每条思路的最新评价重算。仅读取独立快照，不改写派岗计数。"""
    db = net.store
    if db.first("PRAGMA quick_check")[0] != "ok":
        raise ValueError("数据库完整性检查未通过")
    votes = {r["idea"]: bool(r["good"]) for r in db.rows("SELECT idea,good FROM votes")}
    voted = len(votes)
    recomputed = Counter()
    kinds = defaultdict(lambda: defaultdict(Counter))
    count = 0
    for h in db.rows("""SELECT h.sid,h.paths,h.topic_key,s.topic_key AS original,s.phase,
                        json_extract(s.body,'$.trail') AS trail,json_extract(s.body,'$.read.kind') AS kind
                        FROM history h LEFT JOIN sessions s ON h.sid=s.sid"""):
        paths = json.loads(h["paths"])
        if (
            h["phase"] != "完成"
            or h["original"] != h["topic_key"]
            or not h["trail"]
            or paths != json.loads(h["trail"])
        ):
            raise ValueError("交付记录和会话中的路径不一致")
        if len({p["no"] for p in paths}) != len(paths):
            raise ValueError("同次交付出现重复编号")
        for p in paths:
            count += 1
            good = votes.pop(h["sid"] + "-" + str(p["no"]), None)
            for kind, key in participants(p):
                recomputed[kind, key, "used"] += 1
                if good is not None:
                    result = "won" if good else "lost"
                    recomputed[kind, key, result] += 1
                    recomputed[kind, key, "judged"] += 1
                    if kind == "items":
                        group = (
                            h["kind"]
                            if h["kind"] in ("电商商品图", "商业广告", "公益提醒", "通知说明")
                            else "其他"
                        )
                        kinds[key][group][result] += 1
            for key in set(p.get("checked", [])):
                recomputed["items", key, "checked"] += 1
    if votes:
        raise ValueError("存在找不到原稿的评价")
    expected = db.first("""SELECT count(*) FROM sessions WHERE phase='完成'
                           AND json_array_length(body,'$.trail') > 0""")[0]
    if db.first("SELECT count(*) FROM history")[0] != expected:
        raise ValueError("有完成的思路未写入历史")
    stored = Counter(
        {
            (kind, key, field): n
            for kind, values in net.stats.items()
            for key, counts in values.items()
            for field, n in counts.items()
        }
    )
    if stored != recomputed:
        raise ValueError(
            f"有 {len((stored - recomputed) + (recomputed - stored))} 项计数与原路径不一致，已保留原始记录"
        )
    return {
        "topics": db.history_size(),
        "ideas": count,
        "votes": voted,
        "fields": len(recomputed),
        "by_kind": {k: {g: dict(v) for g, v in table.items()} for k, table in kinds.items()},
    }


def contrasts(by_kind):
    """相同方法在两类用途上都有至少六次真实评价且结果分化，只提请复核。"""
    out = []
    for key, groups in by_kind.items():
        high, low = {}, {}
        for name, votes in groups.items():
            n = votes.get("won", 0) + votes.get("lost", 0)
            if n < 6:
                continue
            won = votes.get("won", 0)
            if 10 * won >= 7 * n:
                high[name] = [won, n]
            if 10 * won < 3 * n:
                low[name] = [won, n]
        if high and low:
            out.append({"id": key, "higher": high, "lower": low})
    return sorted(out, key=lambda v: v["id"])


def snapshot(file):
    out = Store()
    if file.is_file():
        try:
            with closing(
                sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
            ) as source:
                source.backup(out.conn)
        except BaseException:
            out.close()
            raise
    return out


def report(net, op="status", key=None):
    net.refresh()
    items = inventory(net)
    if op == "changes":
        return changes(net.store, key, 50, details=True)
    stats = recount(net)
    kinds = stats.pop("by_kind")
    if op == "verify":
        return stats
    if op == "inspect":
        if key not in items:
            raise ValueError("知识编号不存在")
        return {
            **items[key],
            "by_kind": kinds.get(key, {}),
            "changes": changes(net.store, key, details=True),
        }
    if op == "links":
        return {k: v for k, v in links(net).items() if v["used"] or v["judged"]}
    focus = [i for i in items.values() if i["manual"] or i["status"] != "在用"]
    return {
        **stats,
        "status": dict(Counter(i["status"] for i in items.values())),
        "flagged": focus,
        "different_by_kind": contrasts(kinds),
        "new_links": [k for k, v in links(net).items() if not v["prior"] and v["used"]],
        "inactive_posts": [p for p, v in net.posts.items() if v.get("state", "在岗") != "在岗"],
        "posts_without_methods": [p for p in net.posts if not net.of(p)],
    }


def outcomes(store):
    """只汇总创作已完成的交付。按创意和说明分开，不返回原题、原稿或用户标识。"""
    rows = {}
    for row in store.rows("SELECT sid,body FROM sessions WHERE phase='完成' ORDER BY rowid"):
        s = json.loads(row["body"])
        if "history" not in s or "assignment" not in s:
            raise ValueError("创作记录格式不符，请核对数据库")
        branch = "说明" if s["read"]["plain"] else "创意"
        key = branch
        info = rows.setdefault(
            key,
            Counter(
                dict.fromkeys(
                    [
                        "交稿会话",
                        "有成稿",
                        "初稿盲读",
                        "初次通过",
                        "退改",
                        "二次盲读",
                        "改后通过",
                        "退改未过",
                        "交付稿数",
                        "未交路径",
                        "采用会话",
                        "两类均交付",
                        "可比采用稳",
                        "可比采用奇",
                    ],
                    0,
                )
            ),
        )
        info["交稿会话"] += 1
        trail = {v["no"]: v for v in s["trail"]}
        info["交付稿数"] += len(trail)
        info["有成稿"] += int(bool(trail))
        info["未交路径"] += len(s["dropped"])
        phases = {}
        for read in s["history"]:
            no = read["no"]
            previous = phases.get(no, [])
            if bool(previous) != read["revision"] or len(previous) > 1 or any(previous):
                raise ValueError("盲读轮次或重复记录有误")
            phases.setdefault(no, []).append(read["pass"])
            info["二次盲读" if read["revision"] else "初稿盲读"] += 1
            if read["pass"]:
                info["改后通过" if read["revision"] else "初次通过"] += 1
            elif not read["revision"]:
                info["退改"] += 1
        if any(not phases.get(i) or not phases[i][-1] for i in trail):
            raise ValueError("发现未通过盲读的创作稿")
        info["退改未过"] += sum(not path[-1] for path in phases.values())
        adopted = store.ratings(row["sid"])
        valid = {row["sid"] + "-" + str(no): v["post"] for no, v in trail.items()}
        if len(adopted) > 1 or not all(k in valid and v is True for k, v in adopted.items()):
            raise ValueError("采用记录应为至多一条有效交付")
        info["采用会话"] += int(bool(adopted))
        posts = set(valid.values())
        if posts.intersection(("D1", "D2")) and posts.intersection(("D3", "D4", "D5")):
            info["两类均交付"] += 1
            if adopted:
                post = valid[next(iter(adopted))]
                info["可比采用稳" if post in ("D1", "D2") else "可比采用奇"] += 1
    return {k: dict(v) for k, v in sorted(rows.items())}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--database",
        type=Path,
        default=Path(os.environ.get("THINK_DATABASE") or DATA / "platform.sqlite3"),
    )
    sub = cli.add_subparsers(dest="op", required=True)
    for name in ("status", "verify", "links", "inspect", "changes", *ACTIONS):
        p = sub.add_parser(name)
        if name == "changes":
            p.add_argument("id", nargs="?")
        if name == "inspect" or name in ACTIONS:
            p.add_argument("id")
        if name in ACTIONS:
            p.add_argument("--reason", required=True, help="复核依据，不写隐私或口令")
    opts = cli.parse_args()
    try:
        mutate = opts.op in ACTIONS
        if mutate and not opts.database.is_file():
            raise ValueError("目标数据库不存在，拒绝创建空库")
        with closing(Store(opts.database) if mutate else snapshot(opts.database)) as store:
            net = Net(store=store)
            if mutate:
                changed = action(net, opts.op, opts.id, opts.reason)
                result = {"changed": changed, "item": inventory(net)[opts.id]}
            else:
                result = report(net, opts.op, getattr(opts, "id", None))
                if opts.op in ("verify", "status"):
                    result["outcomes"] = outcomes(store)
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.DatabaseError) as err:
        cli.error(str(err))


if __name__ == "__main__":
    main()
