"""分步写作的真实演示数据。保留当时的匿名使用次数，核对两份原稿和两张实际样图。"""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "think"), str(ROOT / "web")]
import thinking
import media
from runtime import Runtime
from flow import Flow
from net import Net


def sample(file):
    return json.loads((ROOT / "web/examples" / (file + ".json")).read_text())


def verify_art(test, image):
    """无图克隆核对路径和摘要。有任一示范图时，严格核对全部原件。"""
    name = thinking.GUIDE_IMAGES[image["path"]]
    test.assertEqual(media.checked_index()["web/" + name][2], image["sha256"])
    raw = thinking.example_image(image["path"])
    if any((thinking.WEB / v).exists() for v in thinking.GUIDE_IMAGES.values()):
        test.assertIsNotNone(raw, image["path"])
        test.assertTrue(raw.startswith(b"\x89PNG"))
        test.assertEqual(hashlib.sha256(raw).hexdigest(), image["sha256"])
    else:
        test.assertIsNone(raw)
    return raw


class WritingDemo(unittest.TestCase):
    def test_reference(self):
        net = Net.isolated()
        net.remember("other", "", sample("before"))
        rt = Runtime(Flow(net, keep=False))
        self.addCleanup(rt.close)
        example = sample("return")
        with patch("runtime.llm._request", side_effect=AssertionError("不得调用文字接口")):
            sheet = rt.guide(example["topic"], 2, "c"*32)
            for stage, answers in zip(("审题", "创意", "元素", "表现"), sample("answers"), strict=True):
                self.assertEqual(sheet["stage"], stage)
                self.assertEqual({t["id"] for t in sheet["tasks"]}, set(answers))
                sheet = rt.sheet(sheet["session"], stage=stage, answers=answers)
                self.assertNotIn("errors", sheet)
            self.assertTrue(sheet["done"])
            self.assertEqual(sheet["read"], example["read"])
            for item, published in zip(sheet["ideas"], example["ideas"], strict=True):
                self.assertEqual({k: v for k, v in item.items() if k != "编号"}, published)
            self.assertNotIn(sheet["session"], json.dumps(example))
            self.assertFalse(sheet["ratings"])

    def test_images_and_sources(self):
        guided = next(a for a in thinking.examples() if a.get("art"))
        self.assertEqual(len(guided["art"]), 2)
        self.assertTrue(all("session" not in row for row in thinking.examples()))
        for image, idea in zip(guided["art"], guided["ideas"], strict=True):
            verify_art(self, image)
            self.assertTrue(image["prompt"].endswith(idea["制作说明"]))
            self.assertNotIn("/home/", image["prompt"])
            self.assertNotIn("编号", idea.keys())
        for url in ["/think/examples/answers.json", "/think/examples/../return-type.png", "/.env"]:
            self.assertIsNone(thinking.example_image(url))


if __name__ == "__main__":
    unittest.main()
