"""只读核验三份试用示意图和对应的文案。"""
from io import BytesIO
from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"web"))
import thinking
from test_guide import verify_art


class TrialArt(unittest.TestCase):
    def test_mapping(self):
        examples=thinking.trial_examples()
        self.assertEqual(list(examples[0]["art"]),["2"])
        self.assertEqual(list(examples[1]["art"]),["1"])
        found=set()
        for n,index in [(0,2),(1,1)]:
            r=examples[n]
            reads=[a for a in r["trial"]["readings"] if a["no"]==r["trail"][index]["no"]]
            pictures=r["art"][str(index)]
            self.assertEqual(len(pictures),2-n)
            for a,v in zip(reads,pictures,strict=True):
                self.assertEqual(a["revision"],v["revision"])
                self.assertIn(a["图上文字"],v["prompt"].replace("\n",""))
                self.assertTrue(v["alt"] and v["review"])
                raw=verify_art(self, v)
                if raw is not None:
                    with Image.open(BytesIO(raw)) as img:
                        self.assertEqual(img.size,(1536,1024) if n else (1024,1536))
                        img.verify()
                found.add(v["path"])
        self.assertEqual(len(found),3)
        self.assertIsNone(thinking.example_image("/think/examples/trial-art.json"))
