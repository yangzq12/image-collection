"""97API 第二阶段离线验收。临时 .env 和传输拦截器不接触实际服务凭据。"""

import asyncio
import base64
import copy
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
import zipfile
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2

sys.path.insert(0, str(Path(__file__).parent))
import handoff
import image_api as api
import recording
from catalog import image_files
from revision import RATIOS
from storage import Busy
from test_platform import sample

MOCK_KEY = "example-key-for-loopback"
TARGET = "https://www.97api.com/v1/images/"
PROMPT = "保留杯子的轮廓和中文标识。\n白色背景，左侧留白。"


def packet(photos=(), ratio="3:4"):
    products = [f"fixture-{i}" for i in range(len(photos))]
    return handoff.compose(
        {"ratio": ratio, "instructions": PROMPT, "products": products, "note": ""},
        recording.products(products),
        photos,
    )


def reply(data, status=200):
    if not isinstance(data, bytes):
        data = json.dumps(data).encode()
    return httpx2.Response(status, stream=httpx2.ByteStream(data))


def send(p, photos=(), check=lambda: None, event=lambda _phase: None):
    return api.draw(p, photos, check=check, event=event)


real_transport = httpx2.AsyncHTTPTransport.handle_async_request


class ImageRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photos = [image_files(sample(10 + n * 25))[0] for n in range(6)]

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.folder / ".env"
        self.enterContext(patch.object(api, "ENV", self.file))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "API97_IMAGE_KEY": MOCK_KEY,
                    "API97_BASE_URL": api.BASE,
                    "THINK_DISABLE_CODEX": "1",
                    "THINK_DISABLE_97API": "0",
                },
            )
        )
        self.transport = self.enterContext(
            patch.object(
                httpx2.AsyncHTTPTransport,
                "handle_async_request",
                side_effect=AssertionError("不允许发出真实请求"),
            )
        )

    def test_image_config_is_independent_and_limited_to_one_destination(self):
        ready = {"ready": True, "provider": "97API", "model": "gpt-image-2.6-ext"}
        self.assertEqual(api.status(), ready)
        os.environ.pop("API97_IMAGE_KEY")
        os.environ.pop("API97_BASE_URL")
        self.assertEqual(api.status(), {**ready, "ready": False})
        self.file.write_text("API97_EXPERT_KEY=unrelated\n")
        self.assertFalse(api.status()["ready"])
        self.file.write_text(
            "\ufeffexport API97_IMAGE_KEY = 'local-only'\nAPI97_BASE_URL=" + api.BASE + "/\n"
        )
        self.assertEqual(api.config(), "local-only")
        with patch.dict(os.environ, API97_IMAGE_KEY=MOCK_KEY):
            self.assertEqual(api.config(), MOCK_KEY)
        for override in ("", "http://www.97api.com/v1", api.BASE + "/other", "https://example.org/"):
            with patch.dict(os.environ, API97_BASE_URL=override):
                self.assertFalse(api.status()["ready"])
        for invalid in ("", "   ", "broken\nheader", "x" * 1025):
            with patch.dict(os.environ, API97_IMAGE_KEY=invalid):
                self.assertFalse(api.status()["ready"])
        with patch.dict(os.environ, THINK_DISABLE_97API="1"):
            p = packet(self.photos)
            self.assertFalse(api.status()["ready"])
            self.assertIn(PROMPT, handoff.prompt(p))
            handoff.archive(p, self.photos)
            with self.assertRaisesRegex(api.ImageError, "未启用"):
                send(p, self.photos)
        self.transport.assert_not_called()

    def test_every_supported_ratio_and_request_mode(self):
        self.assertEqual(set(api.SIZES), set(RATIOS) - {""})
        self.assertEqual(packet(ratio="")["ratio"], "1:1")
        for ratio, size in api.SIZES.items():
            for n in (0, 1, 6):
                req = api.request_fields(PROMPT, ratio, n)
                self.assertEqual(req["method"], "POST")
                self.assertEqual(req["url"], TARGET + ("edits" if n else "generations"))
                common = {
                    "model": "gpt-image-2.6-ext",
                    "size": size,
                    "quality": "high",
                    "prompt": PROMPT,
                }
                if n:
                    self.assertEqual(req["contentType"], "multipart/form-data")
                    self.assertEqual(req["fields"], {**common, "n": "1", "complexity": "high"})
                    self.assertEqual(
                        req["files"],
                        [
                            {
                                "field": "image[]",
                                "mimeType": "image/webp",
                                "file": f"product-{i + 1}.webp",
                            }
                            for i in range(n)
                        ],
                    )
                else:
                    self.assertEqual(req["contentType"], "application/json")
                    self.assertEqual(req["fields"], {**common, "n": 1, "aspect_ratio": ratio})
                    self.assertEqual(req["files"], [])
        for args in (
            (PROMPT, "3:4", True),
            (PROMPT, "3:4", 7),
            (PROMPT, "1:1", -1),
            (PROMPT, "100:1", 0),
            (" ", "1:1", 1),
        ):
            with self.assertRaises(api.ImageError):
                api.request_fields(*args)

    def test_only_confirmed_fields_and_photo_bytes_can_be_sent(self):
        good = packet(self.photos)
        for location, key, bad in [
            ("", "kind", "codex"),
            ("", "ratio", "5:4"),
            ("request", "url", "https://example.org"),
            ("request", "method", "GET"),
            ("request", "contentType", "application/json"),
            ("fields", "model", "other"),
            ("fields", "n", "2"),
            ("fields", "size", "wrong"),
            ("fields", "quality", "low"),
            ("fields", "aspect_ratio", "3:4"),
            ("file", "field", "image"),
            ("file", "file", "different.webp"),
        ]:
            wrong = copy.deepcopy(good)
            dest = {
                "": wrong,
                "request": wrong["request"],
                "fields": wrong["request"]["fields"],
                "file": wrong["request"]["files"][0],
            }[location]
            dest[key] = bad
            with self.subTest(key=key), self.assertRaises(api.ImageError):
                send(wrong, self.photos)
        for invalid in (1.0, True):
            wrong = packet()
            wrong["request"]["fields"]["n"] = invalid
            with self.assertRaises(api.ImageError):
                send(wrong)
        for files in ([], self.photos[:-1], list(reversed(self.photos))):
            with self.assertRaises(Busy):
                handoff.ensure(good, files)
        with self.assertRaises(Busy):
            handoff.ensure(good, self.photos, "0" * 64)
        self.transport.assert_not_called()

    def test_text_and_six_image_requests_over_loopback_match_zip(self):
        received = []
        raw = sample(51)

        class LocalServer(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.path, self.headers, body))
                payload = json.dumps({"data": [{"b64_json": base64.b64encode(raw).decode()}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        with HTTPServer(("127.0.0.1", 0), LocalServer) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            try:

                async def loopback(request):
                    self.assertEqual(request.url.host, "www.97api.com")
                    self.assertEqual(request.method, "POST")
                    request.url = request.url.copy_with(
                        scheme="http", host="127.0.0.1", port=server.server_port
                    )
                    async with httpx2.AsyncHTTPTransport(trust_env=False, retries=0) as transport:
                        response = await real_transport(transport, request)
                        try:
                            return reply(
                                b"".join([b async for b in response.aiter_raw()]), response.status_code
                            )
                        finally:
                            await response.aclose()

                self.transport.side_effect = loopback
                for photos in ([], self.photos):
                    p = packet(photos)
                    steps = []
                    self.assertEqual(send(p, photos, event=steps.append), raw)
                    self.assertEqual(steps, ["drawing", "finishing"])
                    path, headers, body = received[-1]
                    self.assertEqual(headers["Authorization"], "Bearer " + MOCK_KEY)
                    self.assertEqual(headers["Accept-Encoding"], "identity")
                    self.assertNotIn(MOCK_KEY.encode(), body)
                    with zipfile.ZipFile(BytesIO(handoff.archive(p, photos))) as z:
                        manifest = json.loads(z.read("request.json"))
                        self.assertNotIn(MOCK_KEY, z.read("request.json").decode())
                        req = manifest["request"]
                        self.assertEqual(req["fields"]["prompt"], z.read("prompt.txt").decode())
                        self.assertEqual(handoff.prompt(manifest), handoff.prompt(p))
                        self.assertTrue(req["url"].endswith(path))
                        if not photos:
                            self.assertEqual(path, "/v1/images/generations")
                            self.assertEqual(headers.get_content_type(), "application/json")
                            self.assertEqual(json.loads(body), req["fields"])
                            continue
                        self.assertEqual(path, "/v1/images/edits")
                        message = BytesParser(policy=policy.default).parsebytes(
                            ("Content-Type: " + headers["Content-Type"] + "\r\n\r\n").encode() + body
                        )
                        fields, files = {}, []
                        for part in message.iter_parts():
                            key = part.get_param("name", header="content-disposition")
                            name = part.get_filename()
                            content = part.get_payload(decode=True)
                            if name:
                                self.assertEqual(content, z.read(name))
                                files.append(
                                    {"field": key, "file": name, "mimeType": part.get_content_type()}
                                )
                            else:
                                fields[key] = content.decode()
                        self.assertEqual(fields, req["fields"])
                        self.assertEqual(files, req["files"])
            finally:
                server.shutdown()
                worker.join(timeout=2)
        self.assertEqual(len(received), 2)
        self.assertEqual(self.transport.await_count, 2)

    def test_returned_https_link_is_pinned_and_never_receives_the_token(self):
        raw = sample()
        link = "https://cdn.example.org/returned/photo.png?signature=example%2B1"
        self.transport.side_effect = [reply({"data": [{"url": link}]}), reply(raw)]
        ips = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch.object(asyncio.BaseEventLoop, "getaddrinfo", new=AsyncMock(return_value=ips)) as dns:
            self.assertEqual(send(packet()), raw)
        dns.assert_awaited_once_with("cdn.example.org", 443, type=socket.SOCK_STREAM)
        post, get = [c.args[0] for c in self.transport.await_args_list]
        self.assertEqual(post.method, "POST")
        self.assertEqual(get.method, "GET")
        self.assertEqual(get.url.host, "93.184.216.34")
        self.assertEqual(get.headers["Host"], "cdn.example.org")
        self.assertEqual(get.extensions["sni_hostname"], "cdn.example.org")
        self.assertEqual(get.url.query, b"signature=example%2B1")
        self.assertNotIn("Authorization", get.headers)
        self.assertNotIn("Cookie", get.headers)

    def test_refuses_local_download_targets_redirects_and_forwarded_keys(self):
        for link in (
            "http://cdn.example.org/photo",
            "file:///tmp/file",
            "https://abc@host/img",
            "https://example.org:444/image",
            "https://example.org/x#here",
            "https://example.org/\r",
            "https://example.org/?key=" + MOCK_KEY,
            "https://" + "x" * 16385,
        ):
            with (
                self.subTest(link=link[:55]),
                patch.object(asyncio.BaseEventLoop, "getaddrinfo") as lookup,
            ):
                self.transport.reset_mock()
                self.transport.side_effect = [reply({"data": [{"url": link}]})]
                with self.assertRaisesRegex(api.ImageError, "未能取回"):
                    send(packet())
                lookup.assert_not_called()
                self.assertEqual(self.transport.await_count, 1)
        for ip in (
            "::1",
            "127.0.0.1",
            "::ffff:127.0.0.1",
            "10.1.1.1",
            "169.254.169.254",
            "0.0.0.0",
            "224.0.0.1",
        ):
            answers = [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", (ip, 443))]
            with (
                self.subTest(ip=ip),
                patch.object(asyncio.BaseEventLoop, "getaddrinfo", new=AsyncMock(return_value=answers)),
            ):
                with self.assertRaises(api.ImageError):
                    asyncio.run(api.result_request("https://cdn.example.org/file.png"))
        with patch.object(
            api, "result_request", return_value=httpx2.Request("GET", "https://cdn.example.org")
        ):
            self.transport.reset_mock()
            self.transport.side_effect = [
                reply({"data": [{"url": "https://cdn.example.org/picture"}]}),
                reply(b"denied", 302),
            ]
            with self.assertRaisesRegex(api.ImageError, "未能取回"):
                send(packet())
            self.assertEqual(self.transport.await_count, 2)

    def test_failure_is_redacted_and_never_retries_or_drops_photos(self):
        for status, code in [
            (400, "request"),
            (401, "authorization"),
            (402, "balance"),
            (403, "authorization"),
            (429, "limit"),
            (500, "network"),
            (504, "timeout"),
            (307, "network"),
            (200, "output"),
        ]:
            self.transport.reset_mock()
            self.transport.side_effect = [reply({"error": {"message": MOCK_KEY + PROMPT}}, status)]
            with self.subTest(status=status), self.assertRaises(api.ImageError) as cm:
                send(packet(self.photos), self.photos)
            self.assertEqual(str(cm.exception), api.ISSUES[code])
            self.assertEqual(self.transport.await_count, 1)
            self.assertEqual(str(self.transport.await_args.args[0].url), TARGET + "edits")
        for exc, code in [
            (httpx2.ReadTimeout(MOCK_KEY), "timeout"),
            (httpx2.ReadError(MOCK_KEY), "network"),
            (OSError(MOCK_KEY), "network"),
        ]:
            self.transport.reset_mock()
            self.transport.side_effect = exc
            with self.assertRaises(api.ImageError) as cm:
                send(packet())
            self.assertEqual(str(cm.exception), api.ISSUES[code])
            self.assertEqual(self.transport.await_count, 1)

    def test_decode_inline_response_and_bounds(self):
        data = sample()
        encoded = base64.b64encode(data).decode()
        for prefix in (
            "",
            "data:image/png;base64,",
            "data:image/jpeg;base64,",
            "data:image/webp;base64,",
        ):
            self.assertEqual(api.decode(json.dumps({"data": [{"b64_json": prefix + encoded}]})), data)
        for payload in (
            b"not-json",
            b"\xff",
            b"{}",
            b"[]",
            b'{"data":1}',
            b'{"data":[null,0]}',
            b'{"data":[{"b64_json":"?"}]}',
            b'{"data":[{"url":123}]}',
        ):
            with self.assertRaises(api.ImageError):
                api.decode(payload)
        with patch.object(api, "MAX_IMAGE", 8):
            with self.assertRaises(api.ImageError):
                api.decode(json.dumps({"data": [{"b64_json": encoded}]}))
        for body in (b"", b"123456"):
            self.transport.side_effect = [reply(body)]
            with patch.object(api, "MAX_RESPONSE", 5), self.assertRaises(api.ImageError):
                send(packet())

    def test_stop_and_timeout_close_active_request_without_resubmitting(self):
        events = []

        class Stopped(Exception):
            pass

        def check():
            if events:
                raise Stopped()

        async def blocked(req):
            events.append("sent")
            try:
                await asyncio.sleep(60)
            finally:
                events.append("cancelled")

        self.transport.side_effect = blocked
        with self.assertRaises(Stopped):
            send(packet(), check=check)
        self.assertEqual(events, ["sent", "cancelled"])
        with self.assertRaises(Stopped):
            send(packet(), check=check)
        self.assertEqual(self.transport.await_count, 1)
        with patch.object(api, "TIMEOUT", 0.4), self.assertRaisesRegex(api.ImageError, "超时"):
            send(packet())
        self.assertEqual(events, ["sent", "cancelled"] * 2)
        self.assertEqual(self.transport.await_count, 2)

    def test_historical_codex_input_preserves_its_original_fields(self):
        p = packet(self.photos[:1])
        p.update(
            kind="codex",
            version=1,
            request={
                "thread/start": {"developerInstructions": "旧版"},
                "turn/start": {
                    "input": [
                        {"type": "text", "text": "旧提示词"},
                        {"type": "localImage", "path": "product-1.webp"},
                    ]
                },
            },
            policy={"client": "Codex App Server", "tools": ["image_generation"]},
        )
        p["digest"] = recording.fingerprint(p["request"], p["images"])
        with zipfile.ZipFile(BytesIO(handoff.archive(p, self.photos[:1]))) as z:
            self.assertEqual(z.read("prompt.txt").decode(), "旧提示词")
            self.assertEqual(json.loads(z.read("request.json"))["request"], p["request"])
        with self.assertRaises(api.ImageError):
            send(p, self.photos[:1])
        self.transport.assert_not_called()
