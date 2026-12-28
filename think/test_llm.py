"""模型接口离线测试。所有外发路径都被替换为测试响应。"""

import json
import os
import sys
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import llm


def reply():
    return {
        "model": llm.TEXT,
        "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"answer":"好"}'}]}],
        "usage": {
            "input_tokens": 1000,
            "output_tokens": 200,
            "input_tokens_details": {"cached_tokens": 100},
        },
    }


class Gateway(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for ctx in (
            patch.multiple(llm, LEDGER=root / "calls.jsonl", CACHE=root / "cache", ROOT=root),
            patch.dict(
                os.environ,
                {
                    "API97_EXPERT_KEY": "fake-private",
                    "API97_BASE_URL": llm.BASE,
                    "API97_EXPERT_MODEL": llm.TEXT,
                    "THINK_DISABLE_PAID": "0",
                },
            ),
            patch.object(llm, "post", return_value=reply()),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def call(self, scope=""):
        return llm.ask("离线测试", "你来回答", "选不选", {"type": "object"}, scope=scope)

    def test_same_request_pays_once(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            answers = list(pool.map(self.call, [""] * 5))
        self.assertEqual(answers, [{"answer": "好"}] * 5)
        self.assertEqual(llm.post.call_count, 1)
        body = json.loads(llm.post.call_args.args[1])
        self.assertFalse(body["store"])
        self.assertEqual(body["model"], "gpt-6.1-sol")
        self.assertEqual(body["input"][1]["content"][0]["type"], "input_text")
        self.assertEqual(llm.budget()["spent"], 0.000762)
        self.assertEqual(llm.budget()["pending"], 0)
        self.call("另一轮")
        self.assertEqual(llm.budget()["calls"], 2)
        self.assertNotIn("fake-private", llm.LEDGER.read_text())
        self.assertNotIn("选不选", llm.LEDGER.read_text())

    def test_malformed_response_does_not_erase_cost(self):
        llm.post.return_value["output"][0]["content"][0]["text"] = "出错"
        with self.assertRaises(llm.ProviderError):
            self.call()
        self.assertEqual(llm.budget()["spent"], 0.000762)
        self.assertEqual(llm.budget()["failed"], 1)
        self.assertEqual(llm.budget()["pending"], 0)
        self.assertFalse(list(llm.CACHE.glob("*.json")))

    def test_no_silent_model_switch(self):
        llm.post.return_value["model"] = "other"
        with self.assertRaisesRegex(llm.ProviderError, "模型"):
            self.call()

    def test_bad_config_sends_nothing(self):
        for k, v in (
            ("API97_EXPERT_KEY", ""),
            ("API97_BASE_URL", "http://127.0.0.1/"),
            ("API97_EXPERT_MODEL", "other"),
        ):
            with patch.dict(os.environ, {k: v}), self.assertRaises(llm.ProviderError):
                self.call()
        llm.post.assert_not_called()
        self.assertEqual(llm.budget()["calls"], 0)

    def test_refusal_is_not_charged(self):
        llm.post.side_effect = urllib.error.HTTPError("url", 429, "fake-private", {}, None)
        with self.assertRaisesRegex(llm.ProviderError, "HTTP 429"):
            self.call()
        self.assertEqual(llm.post.call_count, 1)
        self.assertEqual(llm.budget()["reserved"], 0)
        self.assertEqual(llm.budget()["spent"], 0)
        self.assertNotIn("fake-private", llm.LEDGER.read_text())

    def test_network_error_holds_budget(self):
        llm.post.side_effect = TimeoutError("fake-private")
        with self.assertRaisesRegex(llm.ProviderError, "未自动重发"):
            self.call()
        self.assertEqual(llm.budget()["pending"], 1)
        self.assertGreater(llm.budget()["reserved"], 0)
        self.assertEqual(llm.post.call_count, 1)
        self.assertNotIn("fake-private", llm.LEDGER.read_text())

    def test_legacy_and_preflight(self):
        llm.LEDGER.write_text('{"ok":true,"yuan":0.000078}\n')
        self.assertEqual(llm.budget()["spent"], 0.000078)
        llm.reserve("挂起的请求", "temp", llm.MAX_USD - 0.000078)
        with self.assertRaises(llm.OverBudget):
            self.call()
        llm.post.assert_not_called()

    def test_damaged_ledger(self):
        for invalid in (
            "{",
            '{"ok":true,"usd":NaN}',
            '{"ref":"x","reserve":-5}',
            '{"ok":true,"usd":true}',
            "null",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(llm.OverBudget):
                llm.LEDGER.write_text(invalid)
                self.call()
        llm.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
