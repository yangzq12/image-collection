"""按修订建议 8.10 交接初稿和把关。旧样例留在 trial.py 的原协议，线上试用走本模块。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flow import B, T, S, L, Flow, task
from storage import pack
from trial import TrialFlow, TrialNet, TrialRuntime, NUM, STEADY, FRESH, GATE, path_ids, visible

INVITE = """分别从指定的岗位写主意。先抓住这道题仅在此处成立的事实或人的处境，把它转成一个能看见的瞬间。
给出的知识用来提醒你注意什么。可以不用，不以答完先问为交稿条件。不要为了用知识而改题意。
每个编号交一条。path 用原编号。ok 表示能否成立。实在立不住才放弃，reason 解释，其余仍按结构填写。
truth 写具体的洞察。picture 只写画面上看得到的事物、动作与相互位置，不加旁白解释、构图术语或目的。
line 给主要一句字或空串。确实用到某条道理才在 item 中填它的编号，否则用空串。basis 写与题目的具体联系。
confirm 只登记确实缺少的原始资料，不要求写手评判自己的作品。不能补造价格、成分、数据或承诺。
needs 只点名非做不可的元素和表现岗位，每层最多两个、合计最多三个，写明它必须决定什么。其余按常规。
各稿的核心关系必须不同，不要给同一件事换景或换说法。正面表达或视觉比喻都应符合本题。
可点名的岗位
"""
INSPECT = """你是独立把关人。逐稿读读者原话，隔离看不见的额外解释。
core 用一句话固定原稿中不可更换的主体、关键动作和视觉关系。首轮直接提取，复核时逐字保留原核心，不改字。
self_contained 仅靠可见画面与图上文字能否成立？若必须靠作者在画外解释才懂，填 false，指出最小可改动处。
same_core 初稿填 true。修改稿对照原稿，换主体、关键动作或把比喻改成另一种均填 false。
principle_ok 独立检查作者申报的方法是否有充分依据，请回答先问，说明判断。作者没申报道理时填 true。
principle_why 写核对理由。道理不适用只取消知识归功，不单独淘汰画面。
允许经过设计的想象。已读得懂就保留原稿，不得要求更换风格、润色已经清楚的文案或另想更出彩的画面。
"""
REPAIR = """你接到一张存在误读的初稿。你是独立编辑，任务只有一次最小修改。
保留原主体、事件或比喻、核心动作和原来点名的工作。只在 picture 和 line 里补缺失的可见证据，或减去引起歧义的细节。
不得换一个新主意，不得解释为什么这个主意好，不新增题目没有的事实。参考中的做法和例子只用来理解，不搬商品或文字。
ok 为 true 时保持核心，note 写明改动在哪里。保不住核心就填 false，note 写具体原因。
"""


class EditorialNet(TrialNet):
    @staticmethod
    def for_seat(available, need):
        if need == "稳":
            product = next((r for r in available if r["post"] == "D2"), None)
            # 产品不对口时不补零分。再次提问让尚未写过的同类岗位先上。
            if product and product["fresh"]:
                return product
        return TrialNet.for_seat(available, need)


class EditorialFlow(TrialFlow):
    def open(self, *args, **kwargs):
        with self.store.transaction():
            step = super().open(*args, **kwargs)
            s = self._get(step["session"])
            s["protocol"] = "8.12"
            self.store.save(s)
            return step

    def post_text(self, pid, items):
        if pid not in STEADY + FRESH:
            return super().post_text(pid, items)
        p = self.net.posts[pid]
        lines = [f"【岗位 {pid} {p['name']}（{p['job']}）】", "定位　"+p["owns"], "怎么想　"+p["how"]]
        for k in items:
            method=self.net.items[k]
            lines.extend(["〔"+k+"〕道理　"+method["why"], "先问　"+method["check"]])
        return "\n".join(lines)

    def tasks(self, s):
        stage = s["stage"]
        if stage == "创意":
            # 产品可以看怎样做。把两份任务分开，避免同一上下文把例子泄漏给出挑稿。
            jobs=[]
            for key in ("product", "idea"):
                subset = [p for p in s["paths"] if self._packet(s,p) == key]
                if not subset:
                    continue
                job = super().tasks({**s,"paths":subset})[0]
                job["id"] = key
                job["rules"] = INVITE + self.roster(s["pool"]["元素"] + s["pool"]["表现"])
                if key == "product":
                    p = subset[0]
                    brief = self.post_text("D2",p["items"])
                    full = Flow.post_text(self,"D2",p["items"])
                    job["input"] = job["input"].replace(brief, full, 1)
                    job["rules"] += "\n你负责稳妥稿。以产品或服务的可见事实立意，做法和举例只供参考，不能把案例事实写进本题。"
                jobs.append(job)
            return jobs
        if stage == "核对" and not s["read"]["plain"]:
            current = path_ids(s)
            schema = S(rows=L(S(no=NUM, on_topic=B, factual=B, readable=B, why=T, core=T,
                                self_contained=B, same_core=B, principle_ok=B, principle_why=T), len(current)))
            values = []
            for p in current:
                key = p["idea"]["item"]
                entry = {"no":p["no"], **visible(p), "盲读": p["reader"]}
                if key:
                    entry.update(道理=self.net.items[key]["why"], 先问=self.net.items[key]["check"])
                if s["revised"]:
                    original = next(v for v in s["history"] if v["no"]==p["no"])
                    entry.update(初稿={k:original[k] for k in ("画面","图上文字")}, 原核心=original["check"]["core"])
                values.append(entry)
            return [task("gate", stage, GATE+"\n"+INSPECT,
                         self.read_text(s)+"\n待核对　"+pack(values), schema)]
        if stage == "修改" and not s["read"]["plain"]:
            jobs = []
            for p in path_ids(s):
                old = next(r for r in s["history"] if r["no"]==p["no"])
                reference = Flow.post_text(self, p["post"], p["items"])
                source = self.read_text(s)+"\n初稿与读者的理解　"+pack(old)+"\n编辑参考\n"+reference
                jobs.append(task("fix-"+str(p["no"]), stage, REPAIR, source, S(ok=B, picture=T, line=T, note=T)))
            return jobs
        return super().tasks(s)

    def _judge(self, s, rows):
        if s["read"]["plain"]:
            return super()._judge(s, rows)
        if any(not c["core"].strip() or not c["principle_why"].strip() for c in rows):
            return ["请逐稿记录必须保留的核心和道理核对依据"]
        if s["revised"]:
            original = {v["no"]: v["check"]["core"] for v in s["history"]}
            if any(original.get(v["no"]) != v["core"] for v in rows):
                return ["复核时的 core 必须与原核心逐字一致，用 same_core 判断画面是否仍保留它"]
        verdicts = [{**c, "readable": c["readable"] and c["self_contained"],
                     "on_topic": c["on_topic"] and c["same_core"]} for c in rows]
        return super()._judge(s, verdicts)

    @staticmethod
    def _packet(s, path):
        return "product" if path["post"] == "D2" and s.get("protocol") == "8.12" else "idea"

    def _draft(self, s, answers):
        if s["stage"] == "创意":
            combined = []
            for key, data in answers.items():
                expected = [p["no"] for p in s["paths"] if self._packet(s,p)==key]
                if sorted(i["path"] for i in data["ideas"]) != sorted(expected):
                    return [key+" 只能填写派给这份任务的路径，每条交一次"]
                combined.extend(data["ideas"])
            answers = {"idea":{"ideas":combined}}
        if s["stage"] == "修改" and not s["read"]["plain"]:
            edited = []
            for p in path_ids(s):
                change = answers["fix-"+str(p["no"])]
                if not change["note"].strip():
                    return [f"fix-{p['no']}　请明确哪处发生了改变或为何无法修改"]
                if change["ok"] and change["picture"] == p["idea"]["picture"] and change["line"] == p["idea"]["line"]:
                    return [f"fix-{p['no']}　修改应消除一处具体的误读"]
                p["edit"] = change["note"]
                edited.append({**p["idea"], "ok": change["ok"], "picture": change["picture"],
                               "line": change["line"], "reason": "" if change["ok"] else change["note"]})
            answers = {"idea":{"ideas":edited}}
        return super()._draft(s, answers)

    def _advance(self, s):
        # 读者的理解与道理适用性分别核对。未核实道理不得占用知识或获得使用票。
        for p in s["paths"]:
            if not p.get("passed") or not p["idea"]["item"]:
                continue
            check = next(v["check"] for v in reversed(s["history"]) if v["no"]==p["no"])
            if not check.get("principle_ok",True):
                p["idea"]["item"] = ""
                p["idea"]["basis"] = "独立核对未认可该道理，保留画面。"+check["principle_why"]
        super()._advance(s)

    def trail(self, s):
        rows = super().trail(s)
        for row, path in zip(rows, s["paths"], strict=True):
            # 创意层没有按顺序逐条试，不推断排在前面的条目都被拒绝。
            creative = set(path["items"])
            row["checked"] = [k for k in row["checked"] if k not in creative or k == row["item"]]
        return rows

    def output(self,s):
        data = super().output(s)
        if data["done"]:
            data["trial"]["edition"] = s.get("protocol", "8.10")
            data["trial"]["edits"] = {str(p["no"]):p["edit"] for p in s["paths"] if p.get("edit")}
        return data


class EditorialRuntime(TrialRuntime):
    net_type = EditorialNet
    flow_type = EditorialFlow
