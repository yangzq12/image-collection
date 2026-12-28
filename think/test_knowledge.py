"""验证提炼方法、停用、跨进程同步、实际使用计数和重启恢复。"""

import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import Catalog
from net import Net
from review import action, changes, outcomes, report, snapshot
from runtime import Busy, Runtime
from studio import Studio
from test_flow import fixture


class Knowledge(unittest.TestCase):
    def test_from_examples_to_selection(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            file = root / "private.sqlite3"
            with (
                closing(Runtime(file, writer=fixture)) as writer,
                closing(Runtime(file, writer=fixture)) as reader,
            ):
                lib = Catalog(writer, root=root)
                other = Catalog(reader, root=root)
                first, second = list(lib.featured)[:2]
                a = {
                    "pic": first,
                    "subject": "咖啡",
                    "say": "热饮让人提神",
                    "see": "杯口升起一股弯曲的蒸汽",
                }
                b = {"pic": second, "subject": "跑鞋", "say": "奔跑很轻松", "see": "跑道绕过鞋底"}
                data = {
                    "name": "让弧线收在主体上",
                    "post": "D2",
                    "check": "存在可见轨迹吗？",
                    "why": "视线沿弧线落到主体",
                    "how": "让主角占据轨迹的一端",
                    "when": "存在运动线索",
                    "not_when": "连接会误导",
                    "terms": "指示曲线甲乙,视觉导向",
                    "examples": [a, b],
                    "confirmed": True,
                }
                for change in (
                    {"post": "Z9"},
                    {"confirmed": 1},
                    {"name": "  "},
                    {"terms": " "},
                    {"examples": []},
                    {"examples": [a, a]},
                    {"examples": [a, {**b, "subject": "咖 啡"}]},
                    {"examples": [a, {**b, "see": a["see"]}]},
                    {"how": "*!" * 200},
                ):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        lib.learn({**data, **change})
                with self.assertRaises(KeyError):
                    lib.learn({**data, "examples": [a, {**b, "pic": "invalid"}]})
                self.assertEqual(len(lib.methods), 96)
                entry = lib.learn(data)
                code = entry["id"]
                with self.assertRaises(Busy):
                    other.learn({**data, "name": "让弧线，收在主体上"})
                self.assertTrue(entry["local"])
                self.assertEqual(other.method(code)["count"], 2)
                self.assertIn(code, [row["id"] for row in other.detail(second)["methods"]])
                self.assertEqual(other.search(method=code)["total"], 2)
                self.assertEqual(other.search(query=code)["total"], 2)
                self.assertEqual(other.find_methods("指示曲线甲乙")[0]["id"], code)
                self.assertIn(code, [m["id"] for m in other.find_methods("一股弯曲的蒸汽")])
                studio = Studio(other)
                saved = studio.save(
                    {"methods": [code], "images": [first, second], "topic": "宣传门店领回钥匙"}
                )
                run = reader.start(saved["topic"], 3, wait=True, focus=[code])
                self.assertEqual(run["state"], "done", run["error"])
                self.assertEqual(run["result"]["ideas"][0]["创意"]["知识编号"], code)
                reader.select(run["session"], 1)
                self.assertEqual(report(writer.flow.net, "inspect", code)["won"], 1)
                self.assertEqual(outcomes(writer.store)["创意"]["可比采用稳"], 1)
                self.assertTrue(report(writer.flow.net, "status")["status"]["在用"])
                disable = {"id": code, "active": False, "status": "在用"}
                with self.assertRaises(ValueError):
                    lib.use_method({**disable, "id": "C02"})
                self.assertFalse(lib.method(code, space="other")["canManage"])
                self.assertTrue(lib.method(code, space="local")["canManage"])
                with self.assertRaises(Busy):
                    lib.use_method(disable, space="other")
                self.assertEqual(lib.use_method(disable)["status"], "停用·人工")
                with self.assertRaises(Busy):
                    other.use_method(disable)
                self.assertEqual(other.find_methods(code), [])
                self.assertNotIn(code, [m["id"] for m in other.find_methods()])
                self.assertEqual(other.find_methods(contributor="other"), [])
                self.assertEqual(other.find_methods(contributor="local")[0]["status"], "停用·人工")
                self.assertEqual(other.summary("local")["mine"]["methods"], 1)
                self.assertEqual(other.summary("other")["mine"]["methods"], 0)
                self.assertEqual(studio.get(saved["id"])["methods"], [code])
                with self.assertRaises(ValueError):
                    reader.start("下一张海报", 1, focus=[code])
                self.assertEqual(reader.status(run["token"])["state"], "done")
            with closing(Runtime(file, writer=fixture)) as restarted:
                lib = Catalog(restarted, root=root)
                self.assertEqual(lib.method(code)["status"], "停用·人工")
                self.assertEqual(lib.search(method=code)["total"], 2)
                self.assertEqual(
                    lib.use_method({"id": code, "active": True, "status": "停用·人工"})["status"], "在用"
                )
                self.assertEqual(lib.find_methods(code)[0]["name"], data["name"])
                self.assertEqual(len(changes(restarted.store, code)), 2)
                self.assertEqual(restarted.select(run["session"], 0)["ratings"], {})
                self.assertEqual(report(restarted.flow.net, "verify")["votes"], 0)
            with closing(snapshot(file)) as store:
                net = Net(store=store)
                self.assertEqual(report(net, "inspect", code)["won"], 0)
                self.assertFalse(action(net, "auto", code, "保留自动判断"))
                with self.assertRaises(ValueError):
                    action(net, "pause", code, "")
                self.assertEqual(len(net.items), 97)

    def test_task_ownership_after_exit(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "test.sqlite3"
            with closing(Runtime(file, writer=fixture)) as rt:
                finished = rt.start("认领钥匙", 1, wait=True)
                self.assertEqual(finished["state"], "done")
                s = rt.flow.open("帮忙找钥匙", 1, kind="auto")
                rt.store.rows("UPDATE jobs SET state='running',owner='999999999/0'")
                rt.store.rows(
                    "INSERT INTO jobs VALUES(?,?,?,'running','999999999/0',0,0,'')",
                    ("2" * 32, s["session"], "sample"),
                )
            with closing(Runtime(file, writer=fixture)) as rt:
                self.assertFalse(rt.active())
                self.assertEqual(rt.status(finished["token"])["state"], "done")
                self.assertEqual(rt.status("2" * 32)["state"], "failed")
                self.assertEqual(rt.retry("2" * 32, wait=True)["state"], "done")
                self.assertEqual(len(rt.store.rows("SELECT sid FROM history")), 2)
                with self.assertRaises(Busy):
                    rt.guide("不能重复使用自动写作的编号", 1, finished["token"])
                rt.guide("使用不同编号", 1, "6" * 32)
                with self.assertRaises(Busy):
                    rt.start("不能重复使用手动写作的编号", token="6" * 32)
                self.assertEqual(report(rt.flow.net, "verify")["ideas"], 2)


if __name__ == "__main__":
    unittest.main()
