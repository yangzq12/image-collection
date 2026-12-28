"""用真实客户端检查 stdio 和 HTTP。隔离数据库并明确禁用模型密钥。"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_think import fake
from test_trial import fixture

WRITER = fake({"D1": 2, "D2": 2, "D3": 2})


def env_for(folder):
    return {"PATH": os.environ["PATH"], "THINK_DATABASE": str(Path(folder) / "isolated.sqlite3"),
            "API97_EXPERT_KEY": "", "PYTHONUTF8": "1"}


def take_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def call(client, name, **params):
    result = await client.call_tool(name, params)
    if result.is_error:
        raise AssertionError(result.content[0].text[:300])
    return json.loads(result.content[0].text)


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, streams):
        async with ClientSession(streams[0], streams[1]) as c:
            await c.initialize()
            names = {t.name: t for t in (await c.list_tools()).tools}
            self.assertEqual(set(names), {"think", "think_search", "think_open", "think_step", "think_feedback",
                                          "think_v6", "think_v6_step", "think_v6_select"})
            blocked = await call(c, "think_v6", topic="没有配置", n=1, paid=True)
            self.assertIn("未配置", blocked["error"])
            lab = await call(c, "think_v6", topic="一张提醒人们认领钥匙的海报", n=3)
            self.assertEqual(lab["revision"],"审题-1")
            for stage in ("审题", "创意", "盲读", "核对", "优选"):
                self.assertEqual(lab["stage"], stage)
                if stage == "创意":
                    stale = await call(c, "think_v6_step", session=lab["session"], revision="审题-1",
                                       answers=json.dumps(fixture(lab["tasks"])))
                    self.assertIn("轮次",stale["error"])
                    self.assertEqual(lab,await call(c, "think_v6_step", session=lab["session"]))
                if stage == "盲读":
                    self.assertNotIn("topic",lab)
                lab = await call(c, "think_v6_step", session=lab["session"], revision=lab["revision"],
                                 answers=json.dumps(fixture(lab["tasks"])))
            self.assertTrue(lab["done"])
            self.assertEqual(len(lab["trial"]["readings"]), 3)
            self.assertIn("error", await call(c, "think_step", session=lab["session"]))
            for number, kind in [(1,"稳"),(2,"奇"),(0,"")]:
                vote = await call(c, "think_v6_select", session=lab["session"], number=number)
                self.assertEqual(vote["preference"],kind)
                self.assertTrue(vote["changed"])
            # 第二次与第一次盲读的任务编号可以完全相同，所有传输方式都要拒收过期答案。
            revised = await call(c, "think_v6", topic="不同题目，在门口招领钥匙的场景。", n=1)
            for phase in ("审题","创意","盲读","核对","修改","盲读","核对","优选"):
                self.assertEqual(revised["stage"],phase)
                ref = revised["revision"]
                if phase=="修改":
                    answer={"fix-1":{"ok":True,"picture":"门边的失物架上挂着一串钥匙，旁边的人正辨认钥匙齿。",
                                     "line":"来认领钥匙","note":"加上失物架与认领人"}}
                else:
                    answer=fixture(revised["tasks"],fail=[1] if ref=="核对-1" else [])
                kwargs={"session":revised["session"],"answers":json.dumps(answer)}
                if ref in {"盲读-2","核对-2"}:
                    for old in ("",phase+"-1"):
                        wrong=await call(c,"think_v6_step",**kwargs,revision=old)
                        self.assertIn("error",wrong)
                    self.assertEqual(revised,await call(c,"think_v6_step",session=revised["session"]))
                revised=await call(c,"think_v6_step",**kwargs,revision="" if phase=="审题" else ref)
                self.assertFalse(revised.get("errors"),revised.get("errors"))
            self.assertTrue(revised["done"])
            self.assertEqual(len(revised["ideas"]),1)
            self.assertEqual(len(revised["trial"]["readings"]),2)
            found = await call(c, "think_search", topic="静音破壁机，早餐准备好也别吵醒孩子", layer="创意",
                               n=2, prioritize=True)
            self.assertEqual(found["total"], 2)
            self.assertTrue(all("静音" in entry["rule"] or "吵醒" in entry["rule"]
                                for entry in found["groups"][0]["methods"]))
            self.assertNotIn("session", found)
            self.assertIn("error", await call(c, "think_search", topic="  "))
            self.assertTrue(all(t.description for t in names.values()))
            disabled = await call(c, "think", topic="不允许发出付费请求")
            self.assertIn("未配置", disabled["error"])
            step = await call(c, "think_open", topic="用一张图表现它安静", n=2)
            self.assertEqual(await call(c, "think_step", session=step["session"]), step)
            for stage in ("审题", "创意", "元素", "表现"):
                self.assertEqual(step["stage"], stage)
                answers = WRITER(step["tasks"])
                for answer in answers.values():
                    for slot in answer.get("slots", []):
                        slot["item"] = ""
                step = await call(c, "think_step", session=step["session"], answers=json.dumps(answers))
                self.assertFalse(step.get("errors"), step.get("errors"))
            self.assertTrue(step["done"])
            self.assertEqual(len(step["ideas"]), 2)
            idea = step["ideas"][0]["编号"]
            for good, changed in [(True, True), (True, False), (False, True), (None, True)]:
                vote = await call(c, "think_feedback", idea=idea, good=good)
                self.assertEqual(vote["changed"], changed)
            return step["session"]

    async def test_stdio(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile("w+") as err:
            opts = StdioServerParameters(command=sys.executable, args=["-IB", str(HERE / "serve.py")], env=env_for(folder))
            async with stdio_client(opts, errlog=err) as streams:
                await self.exercise(streams)

    async def test_http(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile("w+") as err:
            port = take_port()
            addr = f"http://127.0.0.1:{port}"
            child = subprocess.Popen([sys.executable, "-IB", str(HERE / "serve.py"), str(port)],
                                     env=env_for(folder), stdout=err, stderr=err)
            try:
                async with httpx2.AsyncClient(trust_env=False) as client:
                    for _ in range(100):
                        try:
                            health = (await client.get(addr + "/health")).json()
                            break
                        except httpx2.ConnectError:
                            if child.poll() is not None:
                                err.seek(0)
                                self.fail(err.read()[:1000])
                            await asyncio.sleep(.08)
                    else:
                        self.fail("本机测试服务未就绪")
                    self.assertTrue(health["ok"])
                    self.assertFalse(health["ready"])
                    self.assertGreaterEqual(health["items"], 90)
                    async with streamable_http_client(addr + "/mcp", http_client=client) as streams:
                        sid = await self.exercise(streams)
                    r = (await client.get(addr + "/result/" + sid)).json()
                    self.assertEqual(len(r["ideas"]), 2)
                    self.assertFalse(r["ratings"])
                    self.assertEqual((await client.get(addr + "/recent")).json()["rows"][0]["sid"], sid)
                    self.assertEqual((await client.post(addr + "/open", json={})).status_code, 400)
                    self.assertEqual((await client.post(addr + "/open", content=b"{}")).status_code, 415)
                    self.assertEqual((await client.post(addr + "/open", json={"topic": "x" * 140000})).status_code, 413)
                    for header, status in [({"Origin": "https://foreign.example"}, 403), ({"Host": "foreign.example"}, 400)]:
                        response = await client.post(addr + "/open", headers=header, json={"topic": "测试"})
                        self.assertEqual(response.status_code, status)
                    self.assertEqual((await client.post(addr + "/reload", json={})).status_code, 200)
            finally:
                child.terminate()
                try:
                    await asyncio.to_thread(child.wait, 5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    unittest.main()
