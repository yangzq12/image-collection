"""管理本站唯一服务。只操作工作目录、启动文件、启动时刻和端口一致的进程。"""

import argparse
import base64
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ENTRY = ROOT / "web/platform_server.py"
PYTHON = ROOT / ".venv/bin/python"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


class Service:
    def __init__(self, staging=False):
        self.folder = DATA / "think/dev/platform" if staging else DATA
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.pidfile = self.folder / "platform.pid"
        self.env = os.environ.copy()
        if staging:
            self.env.update(
                PORT="13395",
                GALLERY_HOST="127.0.0.1",
                THINK_DISABLE_PAID="1",
                THINK_DATABASE=str(self.folder / "platform.sqlite3"),
                UPLOAD_DIR=str(self.folder / "collection"),
            )
        self.port = int(self.env.get("PORT", "3395"))
        if not 1 <= self.port <= 65535:
            raise ValueError("无效端口")
        self.log = self.folder / "platform.log"

    @staticmethod
    def stamp(pid):
        try:
            stat = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
            return None if stat[0] == "Z" else stat[19]
        except (FileNotFoundError, ProcessLookupError):
            return None

    def pid(self):
        if not self.pidfile.exists():
            return None
        info = json.loads(self.pidfile.read_text())
        pid = info["pid"]
        if type(pid) is not int or pid <= 1:
            raise RuntimeError("进程标记异常，已停止操作")
        if self.stamp(pid) != info["start"]:
            return None
        proc = Path(f"/proc/{pid}")
        try:
            args = (proc / "cmdline").read_bytes().decode().strip("\0").split("\0")
            if (
                info["port"] != self.port
                or (proc / "cwd").resolve() != ROOT
                or args != [str(PYTHON), "-IB", str(ENTRY)]
            ):
                raise RuntimeError("进程或端口与本站不符，保留原进程")
        except (FileNotFoundError, ProcessLookupError):
            return None
        return pid

    def owns_listener(self, pid):
        """核实该进程实际持有端口，再向它提供站点口令。"""
        if not pid:
            return False
        proc = Path(f"/proc/{pid}")
        try:
            listeners = set()
            for row in (proc / "net/tcp").read_text().splitlines()[1:]:
                fields = row.split()
                if fields[3] == "0A" and int(fields[1].split(":")[1], 16) == self.port:
                    listeners.add("socket:[" + fields[9] + "]")
            if not listeners:
                return False
            for fd in (proc / "fd").iterdir():
                try:
                    if os.readlink(fd) in listeners:
                        return True
                except FileNotFoundError:
                    continue
        except (FileNotFoundError, ProcessLookupError):
            pass
        return False

    def request(self, path, auth=True, body=None):
        headers = {}
        if auth:
            secret = (DATA / "password.txt").read_text().strip()
            headers["Authorization"] = (
                "Basic " + base64.b64encode(("gallery:" + secret).encode()).decode()
            )
        if body is not None:
            headers.update({"Content-Type": "application/json", "X-Image-Library": "1"})
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        with HTTP.open(req, timeout=8) as r:
            return r.read()

    def check(self):
        if not self.owns_listener(self.pid()):
            raise RuntimeError("平台尚未监听本站端口")
        try:
            self.request("/", False)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code != 401:
                raise
        else:
            raise RuntimeError("首页缺少登录保护")
        if b"/assets/app.js" not in self.request("/"):
            raise RuntimeError("首页不完整")
        for asset in ("app.css", "app.js", "studio.js", "ui.js", "picker.js"):
            if not self.request("/assets/" + asset):
                raise RuntimeError("页面资源不完整")
        info = json.loads(self.request("/api/info"))
        sample = json.loads(self.request("/api/search", body={"limit": 1}))
        methods = json.loads(self.request("/api/methods", body={"query": "箭头"}))
        if (
            not info["methods"]
            or info["platform"] != "image-collection"
            or not methods["methods"]
            or info["pictures"] != sample["total"]
            or not sample["pictures"]
        ):
            raise RuntimeError("检索未就绪")
        pic = sample["pictures"][0]
        if pic["hasImage"] and not self.request("/media/" + pic["id"]):
            raise RuntimeError("缩略图未就绪")
        return info

    def stop(self):
        pid = self.pid()
        if not pid:
            print("平台已停止")
            return
        if not self.owns_listener(pid):
            raise RuntimeError("本站端口与进程不匹配，已保留原进程")
        current = json.loads(self.request("/api/info"))
        if current.get("platform") != "image-collection":
            raise RuntimeError("端口的服务标识有变化，已保留原进程")
        if current.get("active"):
            raise RuntimeError("仍有写作任务，请先在方案中结束任务")
        if self.pid() != pid:
            raise RuntimeError("进程已经变更，请检查状态")
        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 30
        while self.pid() == pid:
            if time.monotonic() > deadline:
                raise RuntimeError("还在完成请求，未强行终止")
            time.sleep(0.1)
        self.pidfile.unlink(missing_ok=True)
        print(f"已停止平台 PID {pid}", flush=True)

    def start(self):
        if self.pid():
            print("平台已运行")
            return
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((self.env.get("GALLERY_HOST", "0.0.0.0"), self.port))
        with self.log.open("ab") as log:
            child = subprocess.Popen(
                [str(PYTHON), "-IB", str(ENTRY)],
                cwd=ROOT,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        stamp = self.stamp(child.pid)
        self.pidfile.write_text(json.dumps({"pid": child.pid, "start": stamp, "port": self.port}))
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline and child.poll() is None:
            try:
                self.check()
                if child.poll() is None:
                    print(f"平台就绪，端口 {self.port}，PID {child.pid}", flush=True)
                    return
            except (OSError, ValueError, RuntimeError, KeyError):
                pass
            time.sleep(0.25)
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        raise RuntimeError(f"启动未通过检查，详情见 {self.log}")


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("start", "stop", "restart", "status", "check"))
    cli.add_argument("--staging", action="store_true")
    opts = cli.parse_args()
    service = Service(opts.staging)
    with (service.folder / "services.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if opts.action in ("stop", "restart"):
            service.stop()
        if opts.action in ("start", "restart"):
            service.start()
        if opts.action == "status":
            print("图片知识库", service.port, service.pid() or "未运行")
        if opts.action in ("check", "start", "restart"):
            info = service.check()
            print(
                f"图片知识库健康，{info['pictures']} 份案例与素材，{info['photos']} 张本机图片，"
                f"{len(info['methods'])} 条方法，{info['active']} 个运行中任务"
            )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        sys.exit(str(exc)[:260])
