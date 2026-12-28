"""协议边界完全离线验证，子进程只用临时 Python 读写管道。"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parent))
import codex_client as client
import recording
from catalog import image_files
from storage import Store
from test_platform import sample


class ClientBoundary(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.proc = Mock()
        self.tid = "fictional-thread-1"
        self.conn = self.connection()

    def connection(self):
        with patch.object(os, "set_blocking"):
            con = client.Connection(self.proc, str(self.root), 5, client.noop)
        con.send = Mock(return_value={"turn": {"id": "current"}})
        return con

    def dispatch(self, schema):
        packet = recording.packet(
            "校对", "核对字段", "核验", schema, recording.products(["a", "b"]), self.photos
        )
        return recording.Dispatch(
            self.db,
            "art",
            "abc",
            {"stage": "校对", "id": "test"},
            "proof" if schema else "paint",
            "校对",
            packet,
        )

    def client_fixture(self):
        self.db = Store()
        self.addCleanup(self.db.close)
        self.db.conn.executescript(recording.SCHEMA)
        self.photos = [image_files(sample(k))[0] for k in (29, 138)]
        start = {
            "modelProvider": "openai",
            "model": "fixture",
            "approvalPolicy": "never",
            "sandbox": client.READ_ONLY,
            "thread": {"ephemeral": True, "id": self.tid},
        }
        self.conn.send.side_effect = [start, {"turn": {"id": "current"}}]
        self.conn.home = self.root
        self.finished = {
            "method": "turn/completed",
            "params": {"turn": {"id": "current", "status": "completed"}},
        }

    def test_verify_against_the_fields_sent_over_both_protocol_calls(self):
        self.client_fixture()
        schema = {"type": "object"}
        self.conn.receive = Mock(
            side_effect=[
                {
                    "method": "item/completed",
                    "params": {"item": {"type": "reasoning", "text": "内部内容"}},
                },
                {
                    "method": "item/completed",
                    "params": {"item": {"type": "agentMessage", "text": '{"check":"可见内容"}'}},
                },
                self.finished,
            ]
        )
        with self.dispatch(schema) as dispatch:
            tid = self.conn.start(client.role_instructions("校对", "核对字段"), False)
            output = self.conn.run(tid, "核验", schema, self.photos, client.noop)
            dispatch.finish(output)
        log = recording.records(self.db, "art", "abc")[0]
        sent = {name: dict(payload) for (name, payload), kw in self.conn.send.call_args_list}
        self.assertEqual(sent["thread/start"].pop("cwd"), str(self.root))
        self.assertEqual(sent["turn/start"].pop("threadId"), self.tid)
        for ref in log["images"]:
            actual = sent["turn/start"]["input"][ref["index"]]
            path = Path(actual["path"])
            self.assertEqual(recording.digest(path.read_bytes()), ref["sha256"])
            actual["path"] = path.name
        self.assertEqual(log["request"], sent)
        self.assertEqual(log["response"], {"check": "可见内容"})
        self.assertEqual(log["model"], "fixture")
        self.assertEqual(log["tools"], [])
        for private in (str(self.root), self.tid, "内部内容"):
            self.assertNotIn(private, json.dumps(log, ensure_ascii=False))

    def test_changed_role_schema_or_photo_order_rejected_before_submit(self):
        for invalid in ("role", "schema", "photos", "input"):
            with self.subTest(invalid=invalid):
                self.client_fixture()
                self.conn.send.reset_mock()
                schema = {"type": "object"}
                with self.assertRaisesRegex(client.ProviderError, "不一致"), self.dispatch(schema):
                    tid = self.conn.start(
                        client.role_instructions(
                            "校对", "用错指令" if invalid == "role" else "核对字段"
                        ),
                        False,
                    )
                    if invalid == "schema":
                        schema["type"] = "string"
                    if invalid == "photos":
                        self.photos.reverse()
                    self.conn.run(
                        tid, "改动" if invalid == "input" else "核验", schema, self.photos, client.noop
                    )
                self.assertEqual(self.conn.send.call_count, 0 if invalid == "role" else 1)
                log = recording.records(self.db, "art", "abc")[0]
                self.assertEqual(log["state"], "interrupted")
                self.assertEqual(log["issue"], client.MISMATCH)
                self.assertEqual(log["request"]["turn/start"]["outputSchema"]["type"], "object")
                self.assertIsNone(log["model"])
                self.assertIsNone(log["response"])

    def test_image_tool_receipt_contains_outputs_without_paths_or_service_errors(self):
        self.client_fixture()
        png = sample(67)
        path = self.root / "generated_images" / self.tid / "photo.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(png)
        item = {"type": "imageGeneration", "savedPath": str(path), "status": "completed"}
        self.conn.receive = Mock(
            side_effect=[
                {"method": "item/started", "params": {"item": item}},
                {"method": "item/completed", "params": {"item": item}},
                self.finished,
            ]
        )
        with self.dispatch(None) as dispatch:
            tid = self.conn.start(client.PAINTER, True)
            output = self.conn.run(tid, "核验", None, self.photos, client.noop)
            dispatch.finish({"kind": "image", **recording.describe(output)})
        with self.assertRaises(client.ProviderError), self.dispatch(None):
            raise client.ProviderError("未经过滤的异常与本机路径 " + str(path))
        calls = recording.records(self.db, "art", "abc")
        self.assertEqual(calls[0]["tools"], ["image_generation"])
        self.assertEqual(calls[0]["response"]["sha256"], recording.digest(png))
        self.assertEqual(calls[1]["issue"], client.INTERRUPTED)
        self.assertNotIn(str(self.root), json.dumps(calls))

    def test_expired_healthy_cache_refreshes_once_without_blocking(self):
        started = threading.Event()
        finish = threading.Event()

        def handshake(image):
            self.assertFalse(image)
            started.set()
            finish.wait(4)
            return "new"

        with (
            patch.object(client, "config", return_value="test"),
            patch.object(client, "_health", (0, True, "cached")),
            patch.object(client, "connect") as connect,
        ):
            connect.return_value.__enter__.return_value.handshake.side_effect = handshake
            try:
                self.assertEqual(client.health(), (True, "cached"))
                self.assertTrue(started.wait(2))
                self.assertEqual(client.health(), (True, "cached"))
            finally:
                finish.set()
            with client._health_lock:
                self.assertEqual(client.health(), (True, "new"))
            self.assertEqual(connect.call_count, 1)

    def test_account_must_be_chatgpt_and_tools_must_be_off(self):
        cfg = {
            "model": "example",
            "model_provider": "openai",
            "approval_policy": "never",
            "sandbox_mode": "read-only",
            "web_search": "disabled",
            "features": {"image_generation": False},
        }
        for account, option in [
            (None, {}),
            ({"type": "apiKey"}, {}),
            ({"type": "chatgpt"}, {"mcp_servers": {"external": {}}}),
            ({"type": "chatgpt"}, {"model_provider": "custom"}),
            ({"type": "chatgpt"}, {"features": {"image_generation": False, "shell_tool": True}}),
            ({"type": "chatgpt"}, {"chatgpt_base_url": "http://example.org/"}),
        ]:
            with self.subTest(account=account, option=option):
                self.conn.send.side_effect = [
                    {"codexHome": str(self.root)},
                    None,
                    {"account": account},
                    {"config": {**cfg, **option}},
                ]
                with self.assertRaises(client.ProviderError):
                    self.conn.handshake(False)
        self.conn.send.side_effect = [
            {"codexHome": str(self.root)},
            None,
            {"account": {"type": "chatgpt"}},
            {"config": cfg},
        ]
        self.assertEqual(self.conn.handshake(False), "example")
        for opts in ({"networkAccess": True, "type": "readOnly"}, {"type": "workspaceWrite"}):
            self.conn.send.side_effect = [
                {
                    "modelProvider": "openai",
                    "approvalPolicy": "never",
                    "sandbox": opts,
                    "thread": {"ephemeral": True, "id": "abc"},
                }
            ]
            with self.assertRaises(client.ProviderError):
                self.conn.start("工作", False)

    def test_matching_events_and_no_private_trace(self):
        def events(item):
            return {"method": "item/completed", "params": {"item": item}}

        self.conn.receive = Mock(
            side_effect=[
                events({"type": "reasoning", "text": "内部内容"}),
                events({"type": "agentMessage", "text": '{"picture":"作品"}'}),
                {
                    "method": "item/completed",
                    "params": {"threadId": "other", "item": {"type": "agentMessage", "text": "误入"}},
                },
                {
                    "method": "turn/completed",
                    "params": {"turn": {"id": "current", "status": "completed"}},
                },
            ]
        )
        out = self.conn.run(self.tid, "题目", {"type": "object"}, [b"abc"], client.noop)
        self.assertEqual(out, {"picture": "作品"})
        args = self.conn.send.call_args.args[1]
        self.assertEqual(args["sandboxPolicy"], client.READ_ONLY)
        self.assertEqual(args["approvalPolicy"], "never")
        self.assertEqual(len(args["input"]), 2)
        self.assertEqual(Path(args["input"][1]["path"]).read_bytes(), b"abc")
        for tool in ("commandExecution", "mcpToolCall", "imageGeneration", "webSearch", "fileChange"):
            self.conn.receive = Mock(return_value=events({"type": tool}))
            with self.assertRaises(client.ProviderError):
                self.conn.run(self.tid, "题目", {"type": "object"}, [], client.noop)

    def test_native_event_only_current_thread_and_regular_png(self):
        folder = self.root / "generated_images" / self.tid
        folder.mkdir(parents=True)
        good = folder / "result.png"
        good.write_bytes(sample())
        other = self.root / "private.png"
        other.write_bytes(good.read_bytes())
        link = folder / "link.png"
        link.symlink_to(other)
        invalid = folder / "invalid.png"
        invalid.write_bytes(b"not an image")

        def read(path, status="completed"):
            return client.read_png(self.root, self.tid, {"status": status, "savedPath": str(path)})

        for bad in (link, other, invalid, folder / "missing.png"):
            with self.assertRaises(client.ProviderError):
                read(bad)
        with self.assertRaises(client.ProviderError):
            read(good, "failed")
        self.assertEqual(read(good), good.read_bytes())
        self.conn.receive = Mock(
            side_effect=[
                {
                    "method": "item/completed",
                    "params": {"item": {"type": "agentMessage", "text": str(good)}},
                },
                {
                    "method": "turn/completed",
                    "params": {"turn": {"id": "current", "status": "completed"}},
                },
            ]
        )
        with self.assertRaisesRegex(client.ProviderError, "未交付图片"):
            self.conn.run(self.tid, "题目", None, [], client.noop)

    def test_environment_disabled_and_restricted(self):
        with patch.dict(os.environ, THINK_DISABLE_CODEX="1"):
            with patch.object(client.subprocess, "Popen") as popen:
                self.assertFalse(client.health()[0])
                with self.assertRaises(client.ProviderError):
                    client.ask("岗位", "规则", "题目", {"type": "object"})
                popen.assert_not_called()
        script = """import sys, json, os
for line in sys.stdin:
 obj=json.loads(line)
 print(json.dumps({'id':obj['id'], 'result':[os.getcwd(),list(os.environ)]}),flush=True)
"""
        command = [sys.executable, "-IB", "-c", script]
        with (
            patch.object(client, "command", return_value=command),
            patch.dict(os.environ, OPENAI_API_KEY="private", DATABASE_URL="private"),
        ):
            with client.connect(timeout=4) as c:
                cwd, env = c.send("example", {"data": "文" * 40000})
                self.assertEqual(cwd, c.cwd)
                self.assertNotIn("OPENAI_API_KEY", env)
                self.assertNotIn("DATABASE_URL", env)
            self.assertFalse(Path(cwd).exists())
            self.assertIsNotNone(c.proc.poll())

    def test_shutdown_timeout_and_unapproved_requests(self):
        program = [sys.executable, "-IB", "-c", "import sys;sys.stdin.readline();sys.stdin.read()"]
        with patch.object(client, "command", return_value=program):
            start = time.monotonic()
            with (
                self.assertRaisesRegex(client.ProviderError, "等候过久"),
                client.connect(timeout=0.15) as c,
            ):
                c.send("timeout", {})
            self.assertLess(time.monotonic() - start, 3)
            self.assertIsNotNone(c.proc.poll())
        for bad in (
            {"id": 1, "method": "requestApproval"},
            {"id": 1, "error": {"message": "429 private"}},
        ):
            self.conn.pending.extend((json.dumps(bad) + "\n").encode())
            with self.assertRaises(client.ProviderError) as error:
                self.conn.receive()
            self.assertNotIn("private", str(error.exception))
