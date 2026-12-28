"""用手写的步骤样本验收写作界面。只在临时库中运行，禁止连接模型服务。"""

import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx2
import uvicorn
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "think"))

import codex_client
import handoff
import image_api
from agent import current_studio
from platform_server import create_app
from runtime import Runtime
from test_flow import PIC, example
from test_platform import sample

WEB = Path(__file__).resolve().parent


class Example(Runtime):
    """首个任务可以停止。重试仍使用同一组固定输入。"""

    def __init__(self, database):
        self.release = threading.Event()
        self.written = []
        super().__init__(database)

    def writer_sample(self, task, name, check, photos):
        if not self.release.wait(35):
            raise ValueError("验收步骤未按时停止任务")
        check()
        self.written.append((task, name, photos))
        return example(
            task,
            plain=task["id"] == "read" and "价目表" in task["input"],
            picture="一张摊开的餐巾，饮料与小食分别放在横向两栏。"
            if "内容排成横向" in task["input"]
            else PIC,
        )

    def stop(self, token):
        response = super().stop(token)
        self.release.set()
        return response


def main():
    responses = []

    # 从确认表单一路跑到 HTTP 传输边界，响应分别覆盖 PNG、JPEG 和 WebP。
    async def transport(request):
        assert request.method == "POST"
        assert request.headers["authorization"] == "Bearer offline-testing"
        assert str(request.url) == image_api.BASE + (
            "/images/edits" if responses else "/images/generations"
        )
        body = await request.aread()
        assert b"gpt-image-2.6-ext" in body and b"offline-testing" not in body
        assert body.count(b'name="image[]"') == (0, 3, 4)[len(responses)]
        raw = BytesIO()
        Image.new("RGB", (864, 384), (40, 82, 204)).save(raw, ("PNG", "JPEG", "WEBP")[len(responses)])
        responses.append(raw.getvalue())
        result = json.dumps({"data": [{"b64_json": base64.b64encode(raw.getvalue()).decode()}]}).encode()
        return httpx2.Response(200, stream=httpx2.ByteStream(result))

    with (
        tempfile.TemporaryDirectory() as folder,
        patch.dict(
            os.environ, {"THINK_DISABLE_CODEX": "1", "THINK_DISABLE_97API": "1", "UPLOAD_DIR": folder}
        ),
        patch.object(codex_client, "health", return_value=(True, "offline-writing-example")),
        patch.object(codex_client, "config", return_value="never-run"),
        patch.object(image_api, "config", return_value="offline-testing"),
        patch.object(httpx2.AsyncHTTPTransport, "handle_async_request", side_effect=transport),
        patch.object(image_api, "draw", wraps=image_api.draw) as paint,
        patch.object(
            codex_client,
            "ask",
            side_effect=AssertionError("不应校对生成图片"),
        ) as review,
        patch.object(
            codex_client, "connect", side_effect=AssertionError("外部接口不应收到请求")
        ) as provider,
    ):
        rt = Example(Path(folder) / "test.sqlite3")
        (Path(folder) / "sample.png").write_bytes(sample(25))
        (Path(folder) / "sample2.png").write_bytes(sample(62))
        with socket.socket() as listener, patch("worklog.perform", side_effect=rt.writer_sample):
            listener.bind(("127.0.0.1", 0))
            addr = listener.getsockname()
            studio = current_studio(rt)
            # 独立测试图库也能验证图序与撤选，不依赖服务器上的任何原图。
            for i, style in enumerate(("光线", "剪影", "留白")):
                studio.library.write_note({"title": "钥匙认领海报 " + style}, sample(91 + i * 50))
            app = create_app(studio)
            server = uvicorn.Server(
                uvicorn.Config(
                    app, log_level="warning", access_log=False, proxy_headers=False, ws="none"
                )
            )
            worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
            worker.start()
            try:
                deadline = time.monotonic() + 12
                while not server.started:
                    if time.monotonic() > deadline or not worker.is_alive():
                        raise RuntimeError("临时站点没有启动")
                    time.sleep(0.05)
                subprocess.run(
                    ["node", str(WEB / "test-writing.cjs"), str(addr[1]), folder],
                    cwd=WEB,
                    check=True,
                    timeout=105,
                )
                provider.assert_not_called()
                if not rt.written:
                    raise AssertionError("样本记录不符")
                assert paint.call_count == 3 and len(responses) == 3
                review.assert_not_called()
                assert [len(c.args[1]) for c in paint.call_args_list] == [0, 3, 4]
                for c in paint.call_args_list[1:]:
                    assert "图 2 · 配色参考" in handoff.prompt(c.args[0])
                    assert "图 3 · 质感参考" in handoff.prompt(c.args[0])
                assert "图 4 · 修改底图" in handoff.prompt(paint.call_args.args[0])
                assert any(photos for task, _, photos in rt.written if task["id"] == "intake")
                for task, _, photos in rt.written:
                    if photos:
                        assert task["id"] in {"intake", "concept", "E1", "compose"}
                    assert task["id"] not in {"rank", "gate", "blind", "proof", "fix"}
                    assert "3:4" in task["input"], task["id"]
                    assert "只留在我的手稿" not in task["input"]
            finally:
                rt.release.set()
                server.should_exit = True
                worker.join(6)
                rt.close()


if __name__ == "__main__":
    main()
