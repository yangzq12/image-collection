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
