"""在一次性的本机目录重新组装整站。只执行本仓库当前 Git 提交，不接收第三方代码包。"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import backup
import media

CHECK_SITE = """
import json,sys,os
from pathlib import Path
sys.path.insert(0, "web")
from manage import request
port = int(os.environ["PORT"])
def data(url):
    return json.loads(request(port, url, auth=True))
health=data("/api/think/health")
if health["ready"] or health["active"] or not health["guided"]:
    raise RuntimeError("恢复演练需要自动写作关闭且分步写作可用")
counts=[]
for url in ("/api/pictures","/api/library","/api/think/net","/api/think/learning","/api/think/examples"):
    x=data(url)
    if url.endswith("pictures"):
        pics=x["pictures"]
        counts.append(len(pics))
        if pics:
            for key in ("images", "thumbs"):
                request(port,"/"+key+"/"+pics[0]["id"]+".jpg",auth=True)
    elif url.endswith("library"):
        counts.append(len(x["records"]))
        pic=next(iter(x["records"]))
        for key in ("small","big"):
            request(port,"/"+key+"/"+pic+".jpg",auth=True)
    elif url.endswith("net"):
        counts.append(len(x["items"]))
    elif url.endswith("learning"):
        counts.append(len(x["methods"]))
        if not all(e["full"] and e["thumbnail"] for m in x["methods"] for e in m["examples"]):
            raise RuntimeError("复核图不全")
    else:
        counts.append(len(x))
for fn,which in (("pairs","drawn"),("redrawn","again")):
    file=Path("data/observe/"+fn+".json")
    if not file.is_file():
        continue
    v=json.loads(file.read_text())
    ids={r[k] for r in v["rows"] for k in ("with","without")} if fn=="pairs" else set(v)
    for pic in sorted(ids):
        request(port,"/"+which+"/"+pic+".jpg",auth=True)
    counts.append(len(ids))
print(json.dumps({"budget":health["budget"],"counts":counts}))
"""


def ports(n):
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(n)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [str(sock.getsockname()[1]) for sock in sockets]


def unpack_tree(target, area):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True, cwd=ROOT).strip()
    backup.require(Path(git("rev-parse", "--show-toplevel")).resolve() == ROOT,
                   "需要在独立 Git 仓库里重装，避免读取父项目")
    commit = git("rev-parse", "--verify", "HEAD")
    archive = area/"tracked.zip"
    git("archive", "--format=zip", "-o", str(archive), commit)
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            name = item.filename
            backup.require(not name.startswith(("/", "." + "git/")) and ".." not in Path(name).parts
                           and name not in (".env", "data/password.txt"), "源码包异常")
            backup.write(backup.local(target, name), z.read(item))
    return commit


def run(state, pictures, sha, *, browser=False):
    with tempfile.TemporaryDirectory(prefix="knowledge-drill-") as root:
        area = Path(root)
        target = area / "app"
        info = backup.verify(state, target, sha)
        print("私有资料已恢复到新目录，共", len(info["files"]), "个文件", flush=True)
        print("独立源码", unpack_tree(target, area), flush=True)
        rows = media.select(media.checked_index(), "all")
        n = media.transfer(pictures, rows, target)
        result = media.scan(target, rows)
        backup.require(not result["missing"] and not result["changed"], "媒体恢复不完整")
        for name, expected in info["inputs"].items():
            backup.require(backup.digest(backup.local(target, name)) == expected, name+" 与备份基线不同")
        print("恢复媒体", n, "个，基线摘要一致", flush=True)
        (target / ".venv").symlink_to(sys.prefix, target_is_directory=True)
        web, library, think = ports(3)
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "PLAYWRIGHT_BROWSERS_PATH") if k in os.environ}
        env.update(PYTHONUTF8="1", GALLERY_HOST="127.0.0.1", API97_EXPERT_KEY="",
                   PORT=web, LIBRARY_PORT=library, THINK_PORT=think)
        if browser:
            env["NODE_PATH"] = str(ROOT / "web/node_modules")

        def python(*args, capture=False):
            cmd = [sys.executable, "-IB", *args]
            return subprocess.run(cmd, check=True, env=env, cwd=target, timeout=210,
                                  stdout=subprocess.PIPE if capture else None, text=True).stdout
        for name in ("evidence", "learn", "build", "lookup_data", "lookup_eval", "routing_audit",
                     "information", "trial_examples", "picture_audit"):
            python("think/"+name+".py", "check", capture=True)
        python("think/review.py", "--trial", "verify", capture=True)
        print("原始知识、观察、检索、冻结盲评与第六版试用资料可复算", flush=True)
        try:
            python("web/manage.py", "start")
            python("web/manage.py", "check")
            result = json.loads(python("-c", CHECK_SITE, capture=True))
            backup.require(result["budget"] == info["totals"]["budget"], "恢复后的服务账本不符")
            print("网页的图片集、观察、在用及复核方法、展示样例、旧对比和复原图数量", *result["counts"], flush=True)
            python("web/verify-images.py", "--port", web)
            if browser:
                book = str(area / "fieldbook.html")
                python("think/fieldbook.py",book)
                subprocess.run(["node", "web/test-fieldbook.cjs", book],
                               check=True, cwd=target, env=env, timeout=120)
                subprocess.run(["node", "web/test-ui.cjs", "--live", "--report", "--drill"],
                               check=True, cwd=target, env=env, timeout=180)
                python("web/test-guide.py")
            restored = backup.replay(target / backup.LEDGER)
            backup.require(restored == info["totals"]["budget"], "演练期间账本被更改")
        finally:
            python("web/manage.py", "stop")
    print("整站恢复演练完成，临时实例已关闭，账本未变化")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path, help="本机受控的私有状态包")
    parser.add_argument("media", type=Path, help="完整媒体包")
    parser.add_argument("--sha256", help="独立保管的状态包摘要")
    parser.add_argument("--browser", action="store_true", help="还要运行 Playwright 和临时分步工作台")
    args = parser.parse_args()
    run(args.state, args.media, args.sha256, browser=args.browser)


if __name__ == "__main__":
    main()
