"""分别核查试用库的退改和采用，不把缺席计成负票。"""
from pathlib import Path
import sys
import unittest
import json
import os
import subprocess
import tempfile
from contextlib import closing

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import review
from editor import EditorialRuntime
from test_trial import TOPIC, fixture, UPDATE


class Outcomes(unittest.TestCase):
    def test_counts_and_privacy(self):
        def writer(tasks):
            stage=tasks[0]["stage"]
            if stage=="修改":
                return {"fix-2":{"ok":True,"picture":UPDATE[1],"line":"认领","note":"补清楚"},
                        "fix-3":{"ok":False,"picture":"","line":"","note":"不能保留核心"}}
            return fixture(tasks, fail=[2,3] if stage=="核对" and "原核心" not in tasks[0]["input"] else [])
        with closing(EditorialRuntime(writer=writer)) as rt:
            rt.guide("还没写完",3,"9"*32)
            job=rt.start(TOPIC,3,wait=True)
            self.assertEqual(job["state"],"done",job["error"])
            sid=job["session"]
            rt.select(sid,2)
            result=review.outcomes(rt.store)
            self.assertNotIn(sid,json.dumps(result))
            self.assertNotIn("钥匙",json.dumps(result,ensure_ascii=False))
            counts=result["8.12 · 创意"]
            self.assertEqual(counts,{"交稿会话":1,"有成稿":1,"初稿盲读":3,"初次通过":1,"退改":2,"二次盲读":1,
                                    "改后通过":1,"退改未过":1,"交付稿数":2,"未交路径":1,"采用会话":1,
                                    "两类均交付":1,"可比采用稳":0,"可比采用奇":1})
            rt.select(sid,1)
            self.assertEqual(review.outcomes(rt.store)["8.12 · 创意"]["可比采用稳"],1)
            rt.select(sid,0)
            self.assertEqual(review.outcomes(rt.store)["8.12 · 创意"]["采用会话"],0)

    def test_isolated_storage(self):
        with tempfile.TemporaryDirectory() as temp:
            file=Path(temp)/"state.sqlite3"
            with closing(EditorialRuntime(file,writer=lambda tasks: fixture(tasks,plain=True))) as rt:
                r=rt.start(TOPIC,2,wait=True)
                rt.select(r["session"],1)
            def call(*args):
                output=subprocess.check_output([sys.executable,"-IB",str(HERE/"review.py"),"--database",str(file),*args],
                    cwd=temp,env={**os.environ,"API97_EXPERT_KEY":""})
                return json.loads(output)
            self.assertEqual(call("verify")["ideas"],0)
            self.assertFalse(file.exists())
            trial=call("--trial","status")
            self.assertEqual(trial["status"],{"在用":96})
            info=trial["outcomes"]["8.12 · 说明"]
            self.assertEqual(info["采用会话"],1)
            self.assertEqual(info["两类均交付"],0)
            self.assertEqual(info["初次通过"],2)
            self.assertEqual(call("--trial","inspect","E5-target")["name"],"让箭头只有一个落点")
