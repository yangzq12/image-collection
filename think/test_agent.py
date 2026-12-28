"""真实的 MCP 双传输测试。只在临时库填写步骤和保存方案。"""

import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_flow import fixture

HERE = Path(__file__).resolve().parent


async def call(client, name, **params):
    response = await client.call_tool(name, params)
    if response.is_error:
        raise AssertionError(response.content[0].text[:200])
    return json.loads(response.content[0].text)


def isolated(directory):
    return {
        "PATH": os.environ["PATH"],
        "THINK_DATABASE": str(Path(directory) / "isolated.sqlite3"),
        "THINK_DISABLE_CODEX": "1",
        "PYTHONUTF8": "1",
    }


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def exchange(self, streams):
        async with ClientSession(streams[0], streams[1]) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            self.assertEqual(
                {t.name for t in tools},
                {
                    "find_references",
                    "open_reference",
                    "think",
                    "think_step",
                    "think_select",
                    "save_plan",
                },
            )
            self.assertTrue(all(t.description for t in tools))
            search = await call(client, "find_references", query="咖啡", limit=2)
            self.assertEqual(len(search["pictures"]), 2)
            self.assertTrue(search["methods"])
            photo = search["pictures"][0]["id"]
            picture = await call(client, "open_reference", key=photo)
            self.assertNotIn("prompt", picture)
            self.assertNotIn("restore_prompt", picture["record"])
            method = await call(client, "open_reference", key="C02")
            self.assertTrue(method["cases"])
            self.assertIn("error", await call(client, "open_reference", key="../.env"))
            self.assertIn("error", await call(client, "think", topic="禁用客户端", codex=True))
            task = await call(client, "think", topic="找钥匙的社区海报", token="a" * 32, ratio="3:4")
            self.assertEqual(
                task, await call(client, "think", topic="找钥匙的社区海报", token="a" * 32, ratio="3:4")
            )
            self.assertIn("error", await call(client, "think", topic="另一份需求", token="a" * 32))
            self.assertIn(
                "error",
                await call(client, "think", topic="找钥匙的社区海报", token="a" * 32, ratio="1:1"),
            )
            self.assertIn("3:4", task["tasks"][0]["input"])
            sid = task["session"]
            visited = []
            first = task["revision"]
            for _ in range(18):
                if task["done"]:
                    break
                self.assertEqual(len(task["tasks"]), 1)
                visited.append(task["tasks"][0]["id"])
                self.assertEqual(task, await call(client, "think_step", session=sid))
                answers = json.dumps(fixture(task["tasks"]))
                if len(visited) == 2:
                    stale = await call(
                        client, "think_step", session=sid, answers=answers, revision=first
                    )
                    self.assertIn("error", stale)
                first = task["revision"]
                task = await call(client, "think_step", session=sid, answers=answers, revision=first)
            self.assertEqual(visited[0], "intake")
            self.assertEqual(visited[-1], "compose")
            self.assertTrue(task["done"])
            self.assertEqual(len(task["ideas"]), 1)
            self.assertEqual(task["ideas"][0]["制图"]["ratio"], "3:4")
            self.assertEqual(len(task["story"]["steps"]), 18)
            ready = task["model_input"]
            self.assertEqual(ready["ratio"], "3:4")
            self.assertEqual(ready["images"], [])
            self.assertEqual(ready["request"]["fields"]["prompt"], ready["text"])
            self.assertEqual(ready["request"]["fields"]["model"], "gpt-image-2.6-ext")
            self.assertEqual(ready["request"]["files"], [])
            self.assertNotIn("headers", ready["request"])
            self.assertTrue(ready["text"].startswith("【制图任务】"))
            self.assertIn(task["ideas"][0]["制作说明"], ready["text"])
            for i in (1, 0):
                vote = await call(client, "think_select", session=sid, number=i)
                self.assertTrue(vote["changed"])
                self.assertNotIn("preference", vote)
            plan = await call(
                client,
                "save_plan",
                topic=task["topic"],
                title="智能体方案",
                picture=task["ideas"][0]["创意"]["画面"],
                images=[photo],
                methods=["C02"],
            )
            self.assertRegex(plan["route"], r"^/#share/[0-9a-f]{32}$")
            return plan["id"], plan["route"].split("/")[-1]

    def verify(self, env, pid):
        with closing(sqlite3.connect(env["THINK_DATABASE"])) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM votes").fetchone()[0], 0)
            row = db.execute("SELECT body FROM projects WHERE id=?", (pid,)).fetchone()
            self.assertEqual(json.loads(row[0])["title"], "智能体方案")

    async def test_stdio(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile("w+") as err:
            env = isolated(folder)
            params = StdioServerParameters(
                command=sys.executable, args=["-IB", str(HERE / "agent.py")], env=env
            )
            async with stdio_client(params, errlog=err) as streams:
                pid, key = await self.exchange(streams)
            self.verify(env, pid)

    async def test_http(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile("w+") as err:
            env = isolated(folder)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            url = f"http://127.0.0.1:{port}"
            child = subprocess.Popen(
                [sys.executable, "-IB", str(HERE / "test_agent.py"), "--serve-test", str(port)],
                env=env,
                stdout=err,
                stderr=err,
            )
            try:
                async with httpx2.AsyncClient(trust_env=False) as client:
                    for _ in range(250):
                        try:
                            response = await client.get(url + "/api/info")
                        except httpx2.ConnectError:
                            if child.poll() is not None:
                                err.seek(0)
                                self.fail(err.read()[:800])
                            await asyncio.sleep(0.08)
                            continue
                        self.assertEqual(response.status_code, 200)
                        self.assertNotIn("www-authenticate", response.headers)
                        break
                    else:
                        self.fail("测试服务未就绪")
                    for header in (
                        {"Origin": "http://localhost"},
                        {"Host": "invalid.example"},
                        {"X-Forwarded-For": "127.0.0.1"},
                        {"Forwarded": "for=127.0.0.1"},
                    ):
                        self.assertEqual(
                            (await client.post(url + "/mcp", headers=header)).status_code, 403
                        )
                    async with streamable_http_client(url + "/mcp", http_client=client) as streams:
                        pid, key = await self.exchange(streams)
                    self.verify(env, pid)
                    self.assertEqual((await client.get(url + "/api/plan/" + pid)).status_code, 404)
                    response = await client.get(url + "/api/share/" + key)
                    self.assertEqual(response.json()["title"], "智能体方案")
            finally:
                child.terminate()
                try:
                    await asyncio.to_thread(child.wait, 10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    if "--serve-test" in sys.argv:
        import uvicorn
        from agent import Runtime, current_studio, database

        sys.path.insert(0, str(HERE.parent / "web"))
        from platform_server import create_app

        with closing(Runtime(database())) as runtime:
            app = create_app(current_studio(runtime))
            uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[-1]), proxy_headers=False)
    else:
        unittest.main()
