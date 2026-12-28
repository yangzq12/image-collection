"""带认证的图片知识库。网页、业务接口和仅回环可用的 MCP 共享一套处理逻辑。"""

import asyncio
import base64
import binascii
import hmac
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "think"))

import uvicorn
from agent import ERRORS, MAX_BODY, agent, current_studio, database, describe
from catalog import MAX_FILE
from lookup_rank import resources
from revision import RATIOS
from runtime import Runtime
from starlette.applications import Starlette
from starlette.datastructures import Headers, MutableHeaders, UploadFile
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ASSETS = {"app.css", "app.js", "studio.js", "ui.js", "picker.js"}
PASSWORD = ROOT / "data/password.txt"
CSP = (
    "default-src 'self'; base-uri 'none'; object-src 'none'; form-action 'self'; frame-ancestors 'none'; "
    "img-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'"
)
UPLOAD_LIMIT = MAX_FILE + 48 * 1024


def password():
    PASSWORD.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not PASSWORD.exists():
        with os.fdopen(os.open(PASSWORD, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
            out.write(secrets.token_urlsafe(18))
    value = PASSWORD.read_text().strip()
    if not value:
        raise RuntimeError("密码不能为空")
    return value


def authorized(headers, secret):
    try:
        scheme, encoded = headers.get("authorization", "").split(" ", 1)
        given = base64.b64decode(encoded, validate=True)
        return scheme.lower() == "basic" and hmac.compare_digest(given, secret)
    except (ValueError, binascii.Error):
        return False


def match_origin(headers):
    if headers.get("sec-fetch-site") not in (None, "none", "same-origin"):
        return False
    origin = headers.get("origin")
    if origin is None:
        return True
    try:
        u = urlsplit(origin)
        return (
            u.scheme in {"http", "https"}
            and u.netloc == headers.get("host")
            and not (u.path or u.fragment or u.query)
        )
    except ValueError:
        return False


def error(message, status):
    return JSONResponse({"error": message}, status, headers={"Cache-Control": "no-store"})


class Gateway:
    def __init__(self, app, tools, secret):
        self.app = app
        self.tools = tools
        self.secret = ("gallery:" + secret).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.tools(scope, receive, send)
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        path = scope["path"]
        headers = Headers(scope=scope)
        if path in ("/mcp", "/mcp/"):
            peer = scope.get("client")
            if (
                not peer
                or peer[0] != "127.0.0.1"
                or headers.get("host", "").split(":")[0] not in ("localhost", "127.0.0.1")
                or headers.get("origin")
                or headers.get("forwarded")
                or headers.get("x-forwarded-for")
            ):
                return await error("此工具仅供本机客户端使用", 403)(scope, receive, send)
            return await self.tools(scope, receive, send)

        async def secure(event):
            if event["type"] == "http.response.start":
                h = MutableHeaders(scope=event)
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                h["Cross-Origin-Resource-Policy"] = "same-origin"
                h["X-Robots-Tag"] = "noindex"
                h["Content-Security-Policy"] = CSP
                h.setdefault("cache-control", "no-store")
            await send(event)

        if not authorized(headers, self.secret):
            response = error("需要账户和密码", 401)
            response.headers["WWW-Authenticate"] = 'Basic realm="gallery", charset="UTF-8"'
            return await response(scope, receive, secure)
        if scope["method"] == "POST":
            if not match_origin(headers) or headers.get("x-image-library") != "1":
                return await error("请在本网站内操作", 403)(scope, receive, secure)
            size = headers.get("content-length", "")
            if not size.isascii() or not size.isdecimal() or len(size) > 10:
                return await error("需要有效的内容长度", 411)(scope, receive, secure)
            if int(size) > (UPLOAD_LIMIT if path == "/api/upload" else MAX_BODY):
                return await error("提交内容过大", 413)(scope, receive, secure)
        return await self.app(scope, receive, secure)


def create_app(studio, secret):
    library = studio.library
    rt = studio.rt
    tools = agent(studio).streamable_http_app(
        host="127.0.0.1", max_request_body_size=MAX_BODY, max_sessions=64
    )

    def info():
        health = rt.health()
        return {
            **library.summary(),
            "platform": "image-collection",
            "model": health["model"],
            "paid": health["ready"],
            "budget": health["budget"],
            "ratios": RATIOS,
            "active": health["active"],
        }

    def get(request):
        path = request.url.path
        if path == "/":
            return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
        if path in ("/think", "/think/", "/library", "/library/", "/upload"):
            return RedirectResponse("/#home", status_code=303)
        if path == "/favicon.ico":
            return Response(status_code=204)
        if path.startswith("/assets/"):
            name = request.path_params["asset"]
            if name not in ASSETS:
                return error("未找到资源", 404)
            return FileResponse(WEB / name, headers={"Cache-Control": "no-cache"})
        if path.startswith("/media/"):
            file = library.file(request.path_params["key"], request.query_params.get("full") != "1")
            return FileResponse(
                file, headers={"Cache-Control": "private, max-age=86400", "Vary": "Authorization"}
            )
        if path == "/api/info":
            return JSONResponse(info())
        if path.startswith("/api/plan/"):
            return JSONResponse(studio.get(request.path_params["key"]))
        if path.startswith("/api/photo/"):
            key = request.path_params["key"]
            item = library.detail(key)
            item["hasPrompt"] = (
                key in library.base and not key.startswith("asset/") and library.prompt_path.is_file()
            )
            return JSONResponse(item)
        if path.startswith("/api/prompt/"):
            return JSONResponse(library.prompt(request.path_params["key"]))
        if path.startswith("/api/method/"):
            return JSONResponse(library.method(request.path_params["key"]))
        return error("没有这个入口", 404)

    def listing(data):
        allowed = {
            "query",
            "way",
            "source",
            "shape",
            "method",
            "favorite",
            "offset",
            "limit",
            "order",
            "seed",
        }
        if data.keys() - allowed:
            raise ValueError("请检查搜索条件")
        return library.search(**data)

    def methods(data):
        return {
            "methods": library.find_methods(
                data.get("query", ""), data.get("layer", ""), data.get("favorite")
            )
        }

    actions = {
        "search": listing,
        "methods": methods,
        "learn": library.learn,
        "use-method": library.use_method,
        "note": library.write_note,
        "save": studio.save,
        "preview": studio.preview,
        "plans": lambda b: studio.recent(
            b.get("query", ""), b.get("archived", False), b.get("offset", 0)
        ),
        "archive": studio.archive,
        "generate": studio.generate,
        "job": studio.control,
        "adopt": studio.adopt,
    }

    async def post(request: Request):
        action = request.path_params["action"]
        kind = request.headers.get("content-type", "").split(";")[0].lower().strip()
        if action == "upload":
            if kind != "multipart/form-data":
                return error("请提交一张图片和基本信息", 415)
            async with request.form(max_files=1, max_fields=2, max_part_size=32000) as fields:
                image = fields.get("image")
                metadata = fields.get("note")
                if not isinstance(image, UploadFile) or not isinstance(metadata, str):
                    raise ValueError("请选择图片并填写标题")
                raw = await image.read(MAX_FILE + 1)
                body = json.loads(metadata)
                if not isinstance(body, dict):
                    raise ValueError("请填写有效的图片信息")
                return JSONResponse(await asyncio.to_thread(library.write_note, body, raw))
        if action not in actions:
            return error("没有这个入口", 404)
        if kind != "application/json":
            return error("请提交 JSON 对象", 415)
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("请提交有效的对象")
        result = await asyncio.to_thread(actions[action], body)
        return JSONResponse(result)

    async def failure(request, exc):
        if isinstance(exc, (RecursionError, UnicodeError, json.JSONDecodeError)):
            return error("提交的数据格式不正确", 400)
        return error(*describe(exc))

    routes = [
        Route(p, get, methods=["GET"])
        for p in (
            "/",
            "/think",
            "/think/",
            "/library",
            "/library/",
            "/upload",
            "/favicon.ico",
            "/assets/{asset}",
            "/media/{key:path}",
            "/api/prompt/{key:path}",
            "/api/info",
            "/api/photo/{key:path}",
            "/api/method/{key}",
            "/api/plan/{key}",
        )
    ]
    routes.append(Route("/api/{action}", post, methods=["POST"]))
    app = Starlette(
        routes=routes,
        exception_handlers={e: failure for e in (*ERRORS, RecursionError)},
        max_body_size=UPLOAD_LIMIT,
    )
    app.router.redirect_slashes = False
    return Gateway(GZipMiddleware(app, minimum_size=4096, compresslevel=4), tools, secret)


def main():
    os.umask(0o077)
    host = os.environ.get("GALLERY_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "3395"))
    if host not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("请配置本机监听地址")
    runtime = Runtime(database())
    try:
        studio = current_studio(runtime)
        resources()
        app = create_app(studio, password())
        uvicorn.run(
            app,
            host=host,
            port=port,
            log_level="warning",
            access_log=False,
            proxy_headers=False,
            ws="none",
            timeout_keep_alive=7,
            server_header=False,
        )
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
