"""盲选资料、双标准的分母和各组匿名图片校验。"""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).parent))
import picture_library as view
import media
from picture_audit import read, check, STUDY, RESULT


class Pictures(unittest.TestCase):
    def test_totals(self):
        scores=check(read(STUDY),media=view.MEDIA.exists())
        self.assertEqual(scores,read(RESULT))
        self.assertEqual(scores["comparison"]["distinct"],{"G":2,"S":4})
        self.assertEqual(scores["comparison"]["mentions"],{"G":3,"S":8})
        self.assertEqual(scores["comparison"]["steady_topics"],1)
        self.assertEqual(scores["comparison"]["fresh_topics"],6)
        self.assertEqual(scores["comparison"]["same"],1)
        self.assertEqual(scores["revision"]["o"]["right"],20)
        self.assertEqual(scores["revision"]["r"]["right"],30)
        self.assertEqual(scores["revision"]["r"]["none"],4)

    def test_initial_blind_and_details(self):
        doc=view.manifest()
        expected=media.checked_index()
        self.assertEqual(view.available(),view.MEDIA.exists())
        self.assertEqual(len(doc["topics"]),30)
        self.assertEqual(doc["misses"],["p08","p11","p17","p18"])
        count=0
        for row in doc["topics"]:
            self.assertEqual(set(row),{"id","topic","letters"})
            q=row["id"]
            data=view.reveal(q)
            self.assertEqual(bool(row["topic"]),q[0]=="F")
            self.assertTrue(data["topic"])
            self.assertEqual(set(row["letters"]),set(data["letters"]))
            self.assertLessEqual(sum(x["steady"] for x in data["letters"].values()),3)
            for letter in row["letters"]:
                filename=q+"-"+letter+".jpg"
                self.assertIn("web/study-assets/"+filename,expected)
                body=view.photo(filename)
                if view.MEDIA.exists():
                    self.assertTrue(body and body.startswith(b"\xff\xd8"))
                else:
                    self.assertIsNone(body)
                count+=1
        self.assertEqual(count,98)
        self.assertIsNone(view.reveal("p21"))
        for wrong in ("../F02-A.jpg","F02-S1.jpg","p03-C.jpg","f02-A.jpg","F14-F.jpg","F02-A.jpg/.."):
            self.assertIsNone(view.photo(wrong))

    def test_vote_and_image_mismatch(self):
        invalid=read(STUDY)
        invalid["comparison"][0]["votes"]["opus"]["a"]="Z"
        with self.assertRaisesRegex(ValueError,"选项"):
            check(invalid,False)
        with TemporaryDirectory() as directory, patch("picture_audit.PHOTOS",Path(directory)), patch.object(view,"MEDIA",Path(directory)):
            (Path(directory)/"F02-A.jpg").write_bytes(b"unexpected")
            self.assertFalse(view.available())
            self.assertIsNone(view.photo("F02-A.jpg"))
            with self.assertRaisesRegex(ValueError,"图片有变化 F02-A"):
                check(read(STUDY))
        if view.MEDIA.exists():
            invalid=read(STUDY)
            invalid["revision"][0]["rows"]["A"]["hash"]="0"*64
            with self.assertRaisesRegex(ValueError,"图片有变化"):
                check(invalid)
