"""独立图片知识库的进程管理。只操作 PID、目录和启动脚本均核对无误的进程。"""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv/bin/python"
DATA = ROOT / "data"
STAGE = DATA / "think/dev/staging"
SCRIPTS = {"library": "observe/serve.py", "think": "think/serve.py", "web": "web/server.py"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def request(port, path, body=None, auth=False):
    headers = {"Content-Type": "application/json", "X-Image-Library": "1"}
    if auth:
        password = (DATA / "password.txt").read_text().strip()
        headers["Authorization"] = "Basic " + base64.b64encode(("gallery:" + password).encode()).decode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 None if body is None else json.dumps(body).encode(), headers)
    with HTTP.open(req, timeout=6) as response:
        return response.read()


class Service:
    def __init__(self, staging=False):
        self.folder = STAGE if staging else DATA
        self.folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.env = os.environ.copy()
        if staging:
            self.env.update(PORT="13395", LIBRARY_PORT="13396", THINK_PORT="13397",
                            GALLERY_HOST="127.0.0.1", THINK_DATABASE=str(STAGE / "state.sqlite3"),
                            THINK_VOTES=str(STAGE / "votes.sqlite3"),
                            THINK_PREVIEW=str(STAGE / "showcase.json"))
        self.ports = {"web": int(self.env.get("PORT", "3395")),
                      "library": int(self.env.get("LIBRARY_PORT", "3396")),
                      "think": int(self.env.get("THINK_PORT", "3397"))}
        if len(set(self.ports.values())) != 3:
            raise RuntimeError("三个服务需要不同的监听端口")

    def pid_path(self, name):
        return self.folder / (name + ".pid")

    def pid(self, name):
        file = self.pid_path(name)
        if not file.is_file():
            return None
        pid = int(file.read_text())
        if pid <= 1:
            raise RuntimeError("进程号异常，已停止操作")
        path = Path(f"/proc/{pid}")
        try:
            if (path / "stat").read_text().rsplit(") ", 1)[1].startswith("Z"):
                return None
            args = (path / "cmdline").read_bytes().decode().rstrip("\0").split("\0")
            if not args[0]:
                return None
            if ((path / "cwd").resolve() != ROOT or "python" not in Path(args[0]).name
                    or not any((ROOT / arg).resolve() == ROOT / SCRIPTS[name] for arg in args[1:] if arg.endswith(".py"))):
                raise RuntimeError(f"{name} 进程号与服务不匹配，保留原进程")
            if name != "web" and args[-1] != str(self.ports[name]):
                raise RuntimeError(f"{name} 端口与配置不同，保留原进程")
            return pid
        except (FileNotFoundError, ProcessLookupError):
            return None

    def stop(self, name):
        pid = self.pid(name)
        if not pid:
            return
        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 15
        while self.pid(name) == pid:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{name} 仍在处理请求，未强行终止")
            time.sleep(0.15)
        self.pid_path(name).unlink(missing_ok=True)
        print(f"{name} 已停止", flush=True)

    def start(self, name):
        if self.pid(name):
            print(f"{name} 已在运行")
            return
        command = [str(VENV if name != "web" else Path(sys.executable)), "-IB", SCRIPTS[name]]
        if name != "web":
            command.append(str(self.ports[name]))
        file = self.folder / (name + ".log")
        with file.open("ab") as log:
            child = subprocess.Popen(command, env=self.env, cwd=ROOT, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.pid_path(name).write_text(str(child.pid) + "\n")
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if child.poll() is not None:
                break
            try:
                self.check(name)
                time.sleep(.15)
                if child.poll() is None:
                    print(f"{name} 端口 {self.ports[name]} 就绪，PID {child.pid}", flush=True)
                    return
            except (OSError, ValueError, RuntimeError, KeyError):
                pass
            time.sleep(.25)
        raise RuntimeError(f"{name} 未通过就绪检查，详情见 {file.relative_to(ROOT)}")

    def check(self, name):
        port = self.ports[name]
        if not self.pid(name):
            raise RuntimeError(f"{name} 没有运行")
        if name == "web":
            try:
                request(port, "/think")
            except urllib.error.HTTPError as e:
                e.close()
                if e.code != 401:
                    raise
            else:
                raise RuntimeError("网页缺少密码保护")
            if b"/think/app.js" not in request(port, "/think", auth=True):
                raise RuntimeError("工作台页面不完整")
        elif name == "think":
            health = json.loads(request(port, "/health"))
            if not health["ok"] or health["model"] != "gpt-6.1-sol" or not health["items"]:
                raise RuntimeError("思路服务未能加载知识")
        else:
            answer = json.loads(request(port, "/find", {"need": "轻便"}))
            if not answer["办法"]:
                raise RuntimeError("没有观察库结果")

    def integrated(self):
        port = self.ports["web"]
        html = request(port, "/think", auth=True).decode("utf-8")
        assets = set(re.findall(r'(?:src|href)="(/think/[a-z0-9_-]+\.(?:js|css|svg))"', html))
        if not {"/think/app.js", "/think/app.css"} <= assets:
            raise RuntimeError("工作台入口缺少脚本或样式")
        for page in ("/", "/library", *sorted(assets)):
            if not request(port, page, auth=True):
                raise RuntimeError(f"缺失页面 {page}")
        net = json.loads(request(port, "/api/think/net", auth=True))
        finds = json.loads(request(port, "/api/find", {"need": "用图说明它轻便"}, True))
        if not net["items"] or not finds["办法"]:
            raise RuntimeError("集成检查未通过")
        print(f"入口 /think 已连通，{len(net['posts'])} 个岗位，{len(net['items'])} 条方法，"
              f"{len(net['links'])} 条连接，旧库查询返回 {len(finds['办法'])} 种做法")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "restart", "status", "check"))
    parser.add_argument("--staging", action="store_true")
    parser.add_argument("--name", choices=list(SCRIPTS))
    opts = parser.parse_args()
    service = Service(opts.staging)
    names = [opts.name] if opts.name else list(SCRIPTS)
    with (service.folder / "services.lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        if opts.action in ("stop", "restart"):
            for name in reversed(names):
                service.stop(name)
        if opts.action in ("start", "restart"):
            for name in names:
                service.start(name)
        if opts.action == "status":
            for name in names:
                print(name, service.ports[name], service.pid(name) or "未运行")
        if opts.action == "check":
            for name in names:
                service.check(name)
                print(name, "健康")
        if opts.action in ("start", "restart", "check") and not opts.name:
            service.integrated()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as e:
        sys.exit(str(e)[:280])
