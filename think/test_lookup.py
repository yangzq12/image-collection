"""查找案例时不加载模型、不调用外部接口。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "observe"))
from lookup import Library, NOW, OUT, plain
from record_text import with_prompts
from search_text import Conditions, TextIndex, relative


class TestLookup(unittest.TestCase):
    def test_private_prompts_stay_out_of_text(self):
        with TemporaryDirectory() as area:
            path = Path(area) / "library.json"
            path.write_text('{"demo":{"core":"text"}}')
            self.assertNotIn("restore_prompt", with_prompts(path)["demo"])
            private = path.with_name("restore-prompts.json")
            private.write_text('{"demo":"local","unknown":"unused"}')
            self.assertEqual(with_prompts(path), {"demo":{"core":"text","restore_prompt":"local"}})
            self.assertNotIn("restore_prompt", path.read_text())
            private.rename(path.with_name("old.json"))
            private.symlink_to("old.json")
            self.assertNotIn("restore_prompt", with_prompts(path)["demo"])

    @classmethod
    def setUpClass(cls):
        cls.lib = Library(*(json.loads((OUT / path).read_text()) for path in NOW))

    def test_index(self):
        self.assertFalse(TextIndex({}).scores("测试"))
        self.assertEqual(relative({"a": 3, "b": 3}, ["a", "b"]), {"a": 0, "b": 0})
        index = TextIndex({"a": "材质 ABC", "b": "别的东西"})
        self.assertGreater(index.scores("ａｂＣ")["a"], 0)
        self.assertGreater(index.scores("质感")["a"], 0)
        self.assertEqual(index.scores("材质 材质"), index.scores("材质"))

    def test_conditions(self):
        hints = Conditions()
        items = json.loads((ROOT / "data/think/items.json").read_text())
        self.assertEqual(set(hints.index), {item["id"] for item in items})
        self.assertFalse(hints.matches("年轻人", "C45"))
        self.assertIn("轻", hints.matches("特别轻", "C45"))
        self.assertFalse(hints.matches("没有匹配", "X"))

    def test_answer(self):
        for need, expect in [("设备运行时非常安静，不打扰睡觉的人", {"m28", "m13", "m10"}),
                             ("用证据说明包防水", {"m41", "m42"}),
                             ("折叠椅特别轻，出游不用担心重量", {"m45"})]:
            with self.subTest(need=need):
                self.assertFalse(expect.isdisjoint({c["id"] for c in self.lib.cards(need, most=4)}))
                result = self.lib.answer(need)
                self.assertEqual(len(result["办法"]), 12)
                self.assertTrue(all(0 < len(w["near"]) <= 3 for w in result["办法"]))
                self.assertNotIn("near", json.dumps(plain(result), ensure_ascii=False))
                self.assertNotIn("restore_prompt", str(result))

    def test_plain(self):
        for need in ["", "尺码表", "办公室放假通知"]:
            self.assertEqual(self.lib.answer(need), {"难处": "", "办法": []})

    def test_program_imports(self):
        p = subprocess.run([sys.executable, "-IB", "-c",
            "import sys; sys.path.insert(0,'observe'); import serve; serve.LIB.answer('轻便'); "
            "assert not set(sys.modules) & {'torch','local','transformers','models','llm'}"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_deployment_excludes_model_runtimes(self):
        for path in ROOT.glob("requirements*.txt"):
            packages = {x.split("==")[0].strip().lower() for x in path.read_text().splitlines()}
            self.assertFalse(packages & {"torch", "transformers", "safetensors"}, path.name)
        sample = (ROOT / ".env.example").read_text()
        self.assertNotIn("ROUTIO_", sample)
        self.assertNotIn("API97_IMAGE", sample)
        program = ("import sys; sys.path.insert(0, 'think'); "
                   "import serve, runtime, flow; t = flow.Flow(keep=False); t.open('试试'); "
                   "assert not set(sys.modules) & {'torch','local','transformers','models','safetensors'}")
        p = subprocess.run([sys.executable, "-IB", "-c", program], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)


if __name__ == "__main__":
    unittest.main()
