"""跨程序的状态隔离、校验和评价计数。"""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from flow import Flow, normalize_item, run
from net import Net, participants, topic_key
from quality import added_claims, too_close
from storage import Store
from test_think import POSTS, ITEMS, LINKS, fake, net

DATA = {"posts": POSTS, "items": ITEMS, "links": LINKS, "history": {}, "stats": {}}
WRITE = fake({"D1": 2, "D3": 2, "D4": 2})


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.flow = Flow(net(), keep=False)

    def test_input(self):
        for text in [None, 1, {}, " ", "字" * 801]:
            with self.assertRaises(ValueError):
                self.flow.open(text)
        for count in [True, 4, -1, 3.0, "1"]:
            with self.assertRaises(ValueError):
                self.flow.open("题", count)
        for bad in ["../stats", "", 12, "?", "a" * 80]:
            with self.assertRaises(ValueError):
                self.flow.open("题", key=bad)
        for bad in ["../stats", "x' OR 1", "不可查询", None]:
            with self.assertRaises(KeyError):
                self.flow.submit(bad, {})

    def test_isolation(self):
        with patch("net.load_data", side_effect=AssertionError("读了运行库")):
            n = Net(data={})
            self.assertFalse(n.posts or n.items or n.links or n.store.history_size())
            self.assertFalse(n.store.file)
        self.assertTrue(Flow(keep=False).net.items)
        self.assertIsNone(Flow(keep=False).store.file)

    def test_normalization(self):
        self.assertEqual(topic_key("Ａbc　主图 ？"), topic_key("abc 主图"))
        self.assertNotEqual(topic_key("1.5 升装"), topic_key("15升装"))
        self.assertNotEqual(topic_key("8:30"), topic_key("830"))

    def test_claims(self):
        self.assertFalse(added_claims("含 １０％", "这款含10%"))
        self.assertEqual(added_claims("很轻，外出用", "只重 1.5 kg，已获官方认证"), ["1.5kg", "官方认证"])
        self.assertEqual(added_claims("15元", "5元"), ["5元"])
        self.assertTrue(too_close("坐在蓝色的窗台上等一只小鸟过来。", "坐在蓝色的窗台上等一只小鸟过来！"))
        self.assertFalse(too_close("一个圆", "一个三角形"))

    def test_reject_unassigned_and_duplicate(self):
        f = self.flow
        r = f.open("题目")
        sid = r["session"]
        r = f.submit(sid, WRITE(r["tasks"]))
        state = f._get(sid)
        for field, value in [("item", "E1-1"), ("basis", " "), ("picture", "未给出的5元"),
                             ("needs", [{"post": "E1", "why": "一"}] * 2)]:
            a = WRITE(r["tasks"])
            a["idea"]["ideas"][-1][field] = value
            self.assertTrue(f.submit(sid, a)["errors"])
            self.assertEqual(f._get(sid), state)
        a = WRITE(r["tasks"])
        a["idea"]["ideas"][1]["picture"] = a["idea"]["ideas"][0]["picture"]
        self.assertTrue(f.submit(sid, a)["errors"])
        r = f.submit(sid, WRITE(r["tasks"]))
        state = f._get(sid)
        a = WRITE(r["tasks"])
        a["E-3"]["slots"][0]["why"] = ""
        self.assertTrue(f.submit(sid, a)["errors"])
        self.assertEqual(f._get(sid), state)
        self.assertFalse(f.net.past(state["key"]))

    def test_compatible_code_brackets(self):
        for variant in ("C60", " [C60] ", "［ C60 ］", "【C60】", "〔C60〕"):
            row = {"item": variant, "why": "不改其他字段"}
            self.assertEqual(normalize_item(row), {**row, "item": "C60"})
            self.assertEqual(row["item"], variant)
        for raw in ("[]", "〔C60】", "[[C60]]", "【C 60】", "[C60]等", "[C60][C34]"):
            self.assertEqual(normalize_item({"item": raw})["item"], raw)

    def test_bare_placeholders_are_not_designs(self):
        f = self.flow
        r = f.open("定位空决定", 1)
        for _ in range(2):
            r = f.submit(r["session"], WRITE(r["tasks"]))
        answers = WRITE(r["tasks"])
        for bad in ("", "无", "留空。", "待填", "按常规", "不适用"):
            answers["E-1"]["slots"][0]["design"] = bad
            err = f.submit(r["session"], answers)["errors"]
            self.assertIn("design", err[0])
            self.assertEqual(f.resume(r["session"])["stage"], "元素")
        answers["E-1"]["slots"][0]["design"] = "保留图示，留空相邻区域避免误将其当作实物。"
        self.assertEqual(f.submit(r["session"], answers)["stage"], "表现")

    def test_display_brackets_do_not_change_ownership(self):
        f = self.flow
        r = f.open("编号括号", 1)
        sid = r["session"]
        r = f.submit(sid, WRITE(r["tasks"]))
        a = WRITE(r["tasks"])
        for bad in ("〔E1-1〕", "[E1-1]", "[D1-1】", "[]", "〔〔D1-1〕〕", "〔D1-1〕别的说明"):
            a["idea"]["ideas"][0]["item"] = bad
            self.assertTrue(f.submit(sid, a)["errors"])
        a["idea"]["ideas"][0]["item"] = " 〔D1-1〕 "
        r = f.submit(sid, a)
        self.assertEqual(r["stage"], "元素")
        self.assertEqual(f._get(sid)["paths"][0]["idea"]["item"], "D1-1")
        slots = WRITE(r["tasks"])
        for slot in slots["E-1"]["slots"]:
            slot["item"] = "〔" + slot["item"] + "〕"
        self.assertEqual(f.submit(sid, slots)["stage"], "表现")

    def test_done_does_not_double_count(self):
        f = self.flow
        r = run(f, "测试题", WRITE)
        before = copy.deepcopy(f.net.stats)
        self.assertEqual(f.submit(r["session"], {}), r)
        self.assertEqual(f.net.stats, before)
        self.assertEqual(len(f.net.past(topic_key("测试题"))), 3)
        self.assertEqual(len(f.store.recent()), 1)
        self.assertTrue(all("制作说明" in i for i in r["ideas"]))

    def test_feedback_idempotent_and_correctable(self):
        f = self.flow
        r = run(f, "测试题", WRITE)
        iid = r["ideas"][0]["编号"]
        p = r["trail"][0]
        self.assertTrue(f.feedback(iid, True)["changed"])
        self.assertFalse(f.feedback(iid, True)["changed"])
        self.assertTrue(f.feedback(iid, False)["changed"])
        self.assertIs(f.resume(r["session"])["ratings"][iid], False)
        for kind, name in participants(p):
            s = f.net.stats[kind][name]
            self.assertEqual((s["judged"], s["won"], s["lost"]), (1, 0, 1))
        link = f"{p['元素'][0]}>{p['表现'][0]}"
        self.assertEqual(f.net.stats["links"][link]["lost"], 1)
        self.assertTrue(f.feedback(iid, None)["changed"])
        for kind, name in participants(p):
            self.assertEqual(f.net.stats[kind][name]["judged"], 0)
        self.assertFalse(f.resume(r["session"])["ratings"])
        self.assertEqual(len(f.store.audit()), 3)
        for wrong in ["true", "0", [], {}]:
            with self.assertRaises(ValueError):
                f.feedback(iid, wrong)

    def test_stop_review_and_restore(self):
        n = self.flow.net
        p = {"post": "D1", "used_items": ["D1-1"]}
        for i in range(5):
            n.credit(p, False, idea=str(i))
        self.assertEqual(n.status("D1-1"), "在用")
        n.credit(p, True, idea="5")
        self.assertEqual(n.status("D1-1"), "停用·评价")
        self.assertNotIn(n.items["D1-1"], n.of("D1"))
        n.credit(p, True, idea="0")
        self.assertEqual(n.status("D1-1"), "在用")
        for i in range(8):
            n.remember(str(i), "模拟", [{"post": "D2", "checked": ["D2-1"], "used_items": []}])
        self.assertEqual(n.status("D2-1"), "停用·条件")
        n.override("D2-1", "在用", "重新查看适用条件")
        self.assertEqual(n.status("D2-1"), "在用")
        n.override("D2-1", None, "评估原规则")
        self.assertEqual(n.status("D2-1"), "停用·条件")
        self.assertEqual(n.store.audit()[0]["event"], "调整状态")

    def test_confirm_stays_out_of_the_headline(self):
        f = self.flow
        r = f.open("准备查找表", 1)
        for stage in ("审题", "创意", "元素", "表现"):
            if stage in ("元素", "表现"):
                self.assertIn("需要提供真实的适用范围", r["tasks"][0]["input"])
            answers = WRITE(r["tasks"])
            if stage == "创意":
                answers["idea"]["ideas"][0]["confirm"] = "需要提供真实的适用范围"
            r = f.submit(r["session"], answers)
        idea = r["ideas"][0]
        self.assertIn("需要提供真实的适用范围", idea["制作说明"])
        self.assertNotIn("真实的适用范围", idea["创意"]["主要的一句字"])

    def test_named_handoff_is_specific_to_post_and_path(self):
        f = self.flow
        r = f.open("只要两条", 2)
        r = f.submit(r["session"], WRITE(r["tasks"]))
        answers = WRITE(r["tasks"])
        for i, idea in enumerate(answers["idea"]["ideas"]):
            idea["needs"] = [{"post": "E1", "why": f"这条的元素{i}"},
                             {"post": "P1", "why": f"这条的表现{i}"}]
        r = f.submit(r["session"], answers)
        for layer in ("元素", "表现"):
            self.assertEqual(len(r["tasks"]), 2)
            for i, task in enumerate(r["tasks"]):
                self.assertIn(f"这条的{layer}{i}", task["input"])
                self.assertEqual(task["input"].count("这条的"), 1)
            r = f.submit(r["session"], WRITE(r["tasks"]))

    def test_public_notice_review_stays_in_production_notes(self):
        def writer(tasks):
            answer = WRITE(tasks)
            if "read" in answer:
                answer["read"]["kind"] = "公益提醒"
            return answer
        r = run(self.flow, "注意出行安全", writer)
        for idea in r["ideas"]:
            self.assertIn("替代处置", idea["发布前核对"])
            self.assertIn("替代处置", idea["制作说明"])
            self.assertNotIn("替代处置", idea["创意"]["主要的一句字"])

    def test_plain_focus(self):
        r = run(self.flow, "办公室通知", fake({"D1": 2, "D3": 2}, plain=True))
        self.assertEqual({p["post"] for p in r["trail"]}, {"X"})
        self.assertEqual(len({p["focus"] for p in r["trail"]}), 3)
        # 复问时替换假写手的固定画面，保证真的换了表达。
        def more(tasks):
            answer = fake({"D1": 2}, plain=True)(tasks)
            for row in answer.get("idea", {}).get("ideas", []):
                row["picture"] = "实景演示" + str(row["path"])
            return answer
        second = run(self.flow, "办公室通知", more)
        self.assertEqual(len({p["focus"] for p in r["trail"] + second["trail"]}), 6)
        third = run(self.flow, "办公室通知", more)
        self.assertFalse(third["ideas"])
        self.assertTrue(third["dropped"])

    def test_revisit_gives_untested_routes_a_turn(self):
        n = self.flow.net
        read = {"fit": [{"post": p, "why": "适用", "score": score} for p, score in
                        (("D1", 2), ("D2", 0), ("D3", 1), ("D4", 1), ("D5", 2))]}
        key = topic_key("已用自由路径")
        self.assertEqual([x["post"] for x in n.creative(read, 3, key)], ["D1", "D5", "D3"])
        n.remember(key, "已用自由路径", [
            {"post": "D1", "item": "", "checked": ["D1-1", "D1-2", "D1-3"]},
            {"post": "D3", "item": "D3-1", "checked": ["D3-1"]},
            {"post": "D5", "item": "D5-2", "checked": ["D5-1", "D5-2"]}])
        chosen = n.creative(read, 3, key)
        self.assertEqual([x["post"] for x in chosen], ["D5", "D4", "D3"])
        self.assertEqual(chosen[0]["items"], ["D5-3", "D5-4", "D5-1"])
        self.assertEqual(chosen[0]["candidates"][-1]["factors"]["同题已查"], -2)
        other = topic_key("另一道")
        self.assertIn("D1", [x["post"] for x in n.creative(read, 3, other)])

    def test_protocol_repairs_content_once(self):
        count = []
        def writer(tasks):
            count.append([t["id"] for t in tasks])
            a = WRITE(tasks)
            if len(count) == 3:
                a["E-2"]["slots"][0]["design"] = "5元"
            return a
        result = run(self.flow, "有个题目", writer)
        self.assertEqual(len(result["ideas"]), 3)
        self.assertEqual(count[3], ["E-2"])
        self.assertEqual(len(count), 5)

    def test_one_reconsideration_only_after_empty_revisit(self):
        f = self.flow
        attempts = []
        decline = fake({"D1": 2, "D3": 2, "D4": 2}, bad={"D1", "D3", "D4"})
        def writer(tasks):
            t = tasks[0]
            if t["stage"] == "创意":
                attempts.append(t["input"])
                if "仅凭岗位" in t["rules"]:
                    self.assertNotIn("〔", t["input"])
                    return WRITE(tasks)
            return decline(tasks)
        self.assertFalse(run(f, "未曾问过", writer)["ideas"])
        self.assertEqual(len(attempts), 1)
        run(f, "同题续问", WRITE)
        second = run(f, "同题续问", writer)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(second["ideas"]), 3)
        self.assertTrue(all(not t["item"] for t in second["trail"]))
        self.assertFalse(run(f, "同题续问", writer)["ideas"])
        self.assertEqual(len(attempts), 4)

    def test_revisit_with_one_answer_never_redrafted(self):
        run(self.flow, "有一条可交", WRITE)
        count = []
        answer = fake({"D1": 2, "D3": 2, "D4": 2}, bad={"D1", "D3"})
        def writer(tasks):
            count.append(tasks[0]["stage"])
            return answer(tasks)
        r = run(self.flow, "有一条可交", writer)
        self.assertEqual(len(r["ideas"]), 1)
        self.assertEqual(count.count("创意"), 1)

    def test_disk_concurrency(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "state.sqlite3"
            a, b = [Flow(Net(DATA, store=Store(file))) for _ in range(2)]
            r = a.open("同题")
            sid = r["session"]
            self.assertEqual(b.resume(sid), r)
            for _ in range(3):
                r = b.submit(sid, WRITE(r["tasks"]))
            ans = WRITE(r["tasks"])
            with ThreadPoolExecutor(4) as pool:
                done = list(pool.map(lambda f: f.submit(sid, ans), [a, b] * 3))
                self.assertTrue(all(r == done[0] for r in done))
                iid = done[0]["ideas"][0]["编号"]
                votes = list(pool.map(lambda f: f.feedback(iid, True), [a, b] * 3))
            self.assertEqual(sum(r["changed"] for r in votes), 1)
            self.assertEqual(len(b.net.past(topic_key("同题"))), 3)
            self.assertEqual(len(a.store.audit()), 1)
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            for flow in (a, b):
                flow.store.close()
            c = Flow(Net(DATA, store=Store(file)))
            self.assertTrue(c.resume(sid)["ratings"][iid])
            self.assertEqual(c.net.stats["posts"]["D1"]["judged"], 1)
            self.assertEqual(c.store.first("PRAGMA integrity_check")[0], "ok")
            c.store.close()

    def test_two_writers_finish_the_same_path(self):
        # 两个独立 step 会话先后完成创意时，历史都还是空的。
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "state.sqlite3"
            writers = [Flow(Net(DATA, store=Store(file))) for _ in range(2)]
            ends = []
            for f in writers:
                self.addCleanup(f.store.close)
                job = f.open("两人同时做一道题")
                for _ in range(3):
                    job = f.submit(job["session"], WRITE(job["tasks"]))
                ends.append(job)
            def finish(args):
                f, job = args
                return f.submit(job["session"], WRITE(job["tasks"]))
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(finish, zip(writers, ends)))
            self.assertEqual(sorted(len(x["ideas"]) for x in results), [0, 3])
            self.assertEqual(sum(len(x["dropped"]) for x in results), 3)
            self.assertEqual(len(writers[0].net.past(topic_key("两人同时做一道题"))), 3)
            for result in results:
                self.assertTrue(result["done"])
                self.assertEqual(result, writers[0].resume(result["session"]))

    def test_rollback(self):
        f = self.flow
        r = run(f, "故障演练", WRITE)
        iid = r["ideas"][0]["编号"]
        with patch.object(f.store, "log", side_effect=RuntimeError("写入失败")):
            with self.assertRaises(RuntimeError):
                f.feedback(iid, False)
        self.assertEqual(f.resume(r["session"])["ratings"], {})
        self.assertTrue(f.feedback(iid, False)["changed"])

    def test_no_local_inference_or_outgoing_reference_images(self):
        f = Flow(keep=False)
        tasks = f.open("题目")["tasks"]
        read = WRITE(tasks)["read"]
        stages = f.open("另一题")
        task = f.submit(stages["session"], {"read": read})["tasks"][0]
        text = json.dumps(task, ensure_ascii=False)
        self.assertNotIn("restore_prompt", text)
        self.assertNotIn("pitt/", text)
        self.assertNotIn("jd/", text)
        self.assertNotIn("input_image", text)


if __name__ == "__main__":
    unittest.main()
