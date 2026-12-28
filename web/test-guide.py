"""在临时回环端口和独立的会话数据库测试网页分步写作。显式禁用自动写手。"""
from contextlib import closing, ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "think")]
from manage import request
from net import Net, Store


def free_ports():
    with closing(socket.socket()) as web, closing(socket.socket()) as think:
        web.bind(("127.0.0.1", 0))
        think.bind(("127.0.0.1", 0))
        return web.getsockname()[1], think.getsockname()[1]


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
    proc.wait(timeout=8)


def run(kind):
    os.umask(0o077)
    web, think = free_ports()
    with tempfile.TemporaryDirectory() as directory, ExitStack() as jobs:
        db = Path(directory) / "test.sqlite3"
        # 仅复制示范稿写成之前的匿名岗位和方法计数，初始会话和投票都为空。
        net = Net.isolated()
        if kind == "books":
            net.remember("earlier", "", json.loads((HERE / "examples/before.json").read_text()))
        with closing(Store(db)) as store:
            store.set("stats", net.stats)
        net.store.close()
        env = {**os.environ, "GALLERY_HOST": "127.0.0.1", "PORT": str(web), "THINK_PORT": str(think),
               "THINK_DATABASE": str(db), "THINK_VOTES": str(Path(directory) / "votes.sqlite3"),
               "THINK_PREVIEW": "", "API97_EXPERT_KEY": "", "PYTHONUTF8": "1"}
        for args in [["think/serve.py", str(think)], ["web/server.py"]]:
            proc = subprocess.Popen([sys.executable, "-IB", *args], cwd=ROOT, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            jobs.callback(stop, proc)
        deadline = time.monotonic()+20
        while True:
            try:
                ready = json.loads(request(web, "/api/think/health", auth=True))
                if ready.get("ready") is not False or not ready.get("guided"):
                    raise RuntimeError("仅允许禁用自动写作的隔离测试服务")
                break
            except (OSError, ValueError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("分步写作测试实例未就绪")
                time.sleep(.2)
        if json.loads(request(web, "/api/think/recent", auth=True))["rows"]:
            raise RuntimeError("不是空白测试会话")
        script = "test-six.cjs" if kind == "trial" else "test-guide.cjs"
        subprocess.run(["node", str(HERE / script), str(web), kind], env=env, cwd=ROOT, check=True, timeout=150)
        with closing(Store(db)) as store:
            if store.first("SELECT count(*) FROM jobs")[0] or store.first("SELECT count(*) FROM votes")[0]:
                raise RuntimeError("出现非预期自动写作或投票")
            expected = {"books": 1, "series": 2, "trial": 0}[kind]
            if store.first("SELECT count(*) FROM history")[0] != expected:
                raise RuntimeError("重复落库或未记录")
        if kind == "trial":
            with closing(Store(db.with_name("test.trial.sqlite3"))) as store:
                expected = 2
                if store.first("SELECT count(*) FROM history")[0] != expected or store.first(
                        "SELECT count(*) FROM jobs")[0] or store.first("SELECT count(*) FROM votes")[0]:
                    raise RuntimeError("试用任务、采用记录或历史条数不符")
        print(f"只写入 {expected} 份临时交稿，0 个自动任务，0 张评价票")


if __name__ == "__main__":
    run("books")
    run("series")
    run("trial")
