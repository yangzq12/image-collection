"""可信内网的图片知识库。网页、业务接口和仅回环可用的 MCP 共享一套处理逻辑。"""

import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
import threading
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "think"))

import codex_client
import handoff
import materials
import roster
import uvicorn
from agent import ERRORS, MAX_BODY, agent, current_studio, database, describe
from catalog import MAX_FILE
from lookup_rank import resources
from picture_search import split_query
from revision import RATIOS
from runtime import Runtime
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.datastructures import Headers, MutableHeaders, UploadFile
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ASSETS = set((WEB / "assets.txt").read_text().splitlines())
SPACE = re.compile("[a-f0-9]{64}")
CSP = (
    "default-src 'self'; base-uri 'none'; object-src 'none'; form-action 'self'; frame-ancestors 'none'; "
    "img-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'"
)
UPLOAD_LIMIT = MAX_FILE + 48 * 1024
# 只公开人工安装的虚构产品演示。不能用这个入口读取会话、项目或任意本机文件。
EXAMPLE_FILES = {
    "case.json",
    "case-log.json",
    "case-records.zip",
    "case-inputs.json",
    "case-1.zip",
    "case-2.zip",
    "case-revision.zip",
    "poster-sent.webp",
    "revision-sent.webp",
    "product.webp",
    "product-full.webp",
    "poster.webp",
    "poster.png",
    "revision.webp",
    "revision.png",
}
BOOK_FILES = {
    "book.json",
    "book.webp",
    "book.png",
    "book-log.json",
    "book-records.zip",
    "book-inputs.json",
    "book-1.zip",
    "book-2.zip",
    "book-sent.webp",
}


def workspace(request):
    """让同一浏览器找回自己的方案。图库、方法和搜索均可直接访问。"""
    token = request.cookies.get("ic_space", "")
    if not SPACE.fullmatch(token):
        token = secrets.token_hex(32)
        request.state.new_space = token
    return hashlib.sha256(token.encode()).hexdigest()


def remember(request, response):
    if token := getattr(request.state, "new_space", None):
        response.set_cookie(
            "ic_space",
            token,
            max_age=365 * 86400,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            path="/api",
        )
    return response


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
    def __init__(self, app, tools):
        self.app = app
        self.tools = tools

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

        if scope["method"] == "POST":
            if not match_origin(headers) or headers.get("x-image-library") != "1":
                return await error("请在本网站内操作", 403)(scope, receive, secure)
            size = headers.get("content-length", "")
            if not size.isascii() or not size.isdecimal() or len(size) > 10:
                return await error("需要有效的内容长度", 411)(scope, receive, secure)
            if int(size) > (UPLOAD_LIMIT if path in ("/api/upload", "/api/material") else MAX_BODY):
                return await error("提交内容过大", 413)(scope, receive, secure)
        return await self.app(scope, receive, secure)


def create_app(studio):
    library = studio.library
    rt = studio.rt
    tools = agent(studio).streamable_http_app(
        host="127.0.0.1", max_request_body_size=MAX_BODY, max_sessions=64
    )

    sample = library.root / "data/think/showcase"

    def example_available(files):
        return all(
            (sample / name).is_file() and (sample / name).resolve() == sample / name for name in files
        )

    def info(space):
        health = rt.health()
        return {
            **library.summary(space),
            "platform": "image-collection",
            "model": health["model"],
            "codex": health["ready"],
            "example": example_available(EXAMPLE_FILES),
            "hasMaterials": materials.available(studio.db, space),
            "bookExample": example_available(BOOK_FILES),
            "ratios": RATIOS,
            "active": health["active"],
        }

    def get(request):
        path = request.url.path
        if path == "/":
            return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
        if path in ("/think", "/think/"):
            return RedirectResponse("/#create", status_code=303)
        if path in ("/library", "/library/", "/upload"):
            return RedirectResponse("/#home", status_code=303)
        if path == "/favicon.ico":
            return Response(status_code=204)
        if path.startswith("/assets/"):
            name = request.path_params["asset"]
            if name not in ASSETS:
                return error("未找到资源", 404)
            return FileResponse(WEB / name, headers={"Cache-Control": "no-cache"})
        if path.startswith("/media/"):
            check = request.query_params.get("reference")
            if check is not None:
                if not re.fullmatch("[a-f0-9]{64}", check):
                    raise ValueError("请从本次制图输入中查看图库参考")
                content = handoff.reference(library, request.path_params["key"], check)
                return Response(
                    content, media_type="image/webp", headers={"Cache-Control": "private, no-store"}
                )
            file = library.file(request.path_params["key"], request.query_params.get("full") != "1")
            return FileResponse(file, headers={"Cache-Control": "private, max-age=86400"})
        if path == "/api/roles" or path.startswith("/api/role/"):
            library.refresh()
            with rt.store.mutex:
                data = (
                    roster.overview(rt.flow)
                    if path == "/api/roles"
                    else roster.detail(rt.flow, request.path_params["key"])
                )
            return JSONResponse(data)
        if path == "/api/info":
            data = info(workspace(request))
            if request.query_params.get("start") == "1":
                data["firstPage"] = library.search()
            return remember(request, JSONResponse(data))
        if path.startswith("/api/example/"):
            name = request.path_params["asset"]
            group = BOOK_FILES if name in BOOK_FILES else EXAMPLE_FILES
            if name not in group or not example_available(group):
                raise KeyError("没有安装演示素材")
            return FileResponse(sample / name, headers={"Cache-Control": "no-cache"})
        if path.startswith("/api/share/"):
            return JSONResponse(studio.shared(request.path_params["key"]))
        if path.startswith("/api/attachment/"):
            item = request.query_params.get("position", "0")
            if item not in ("0", "1", "2"):
                raise ValueError("无效的附件位置")
            data = rt.illustrations.view(request.path_params["key"], workspace(request), int(item))
            return Response(
                data, media_type="image/webp", headers={"Cache-Control": "private, no-store"}
            )
        if path.startswith("/api/art/"):
            key = request.path_params["key"]
            download = request.query_params.get("download") == "1"
            small = not download and request.query_params.get("full") != "1"
            data = rt.illustrations.file(key, workspace(request), small)
            headers = {"Cache-Control": "private, no-store"}
            if download:
                headers["Content-Disposition"] = f'attachment; filename="design-{key[:10]}.png"'
            return Response(data, media_type="image/webp" if small else "image/png", headers=headers)
        if path.startswith("/api/material/"):
            data = materials.image(
                studio.db,
                workspace(request),
                request.path_params["key"],
                small=request.query_params.get("full") != "1",
            )
            return Response(
                data, media_type="image/webp", headers={"Cache-Control": "private, no-store"}
            )
        if path.startswith("/api/plan/"):
            personal = studio.in_space(workspace(request))
            return JSONResponse(personal.get(request.path_params["key"]))
        if path.startswith("/api/photo/"):
            key = request.path_params["key"]
            item = library.detail(key, workspace(request))
            item["hasPrompt"] = (
                key in library.base and not key.startswith("asset/") and library.prompt_path.is_file()
            )
            return JSONResponse(item)
        if path.startswith("/api/prompt/"):
            return JSONResponse(library.prompt(request.path_params["key"]))
        if path.startswith("/api/method/"):
            return JSONResponse(library.method(request.path_params["key"], workspace(request)))
        return error("没有这个入口", 404)

    def contributor(data, space):
        mine = data.pop("mine", False)
        if type(mine) is not bool:
            raise ValueError("请检查个人筛选条件")
        return space if mine else None

    def listing(data, *, space):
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
        who = contributor(data, space)
        related = data.pop("related", False)
        if data.keys() - allowed or type(related) is not bool:
            raise ValueError("请检查搜索条件")
        page = library.search(**data, contributor=who)
        query = data.get("query", "")
        if related and query.strip():
            page["methods"] = library.find_methods(query, pictures=page["pictures"])[:6]
        return page

    def methods(data, *, space):
        who = contributor(data, space)
        if data.keys() - {"query", "layer", "favorite"}:
            raise ValueError("请检查方法筛选条件")
        result = {"methods": library.find_methods(**data, contributor=who)}
        _, excluded = split_query(data.get("query", ""))
        if excluded:
            result["excluded"] = list(excluded)
        return result

    actions = {
        "search": listing,
        "methods": methods,
    }
    contributions = {
        "observe": library.observe,
        "learn": library.learn,
        "use-method": library.use_method,
        "note": library.write_note,
    }
    personal_actions = {
        "save": "save",
        "materials": "photos",
        "discard-material": "discard_photo",
        "preview": "preview",
        "plans": "list_plans",
        "progress": "progress",
        "archive": "archive",
        "generate": "generate",
        "render-input": "render_input",
        "render-files": "render_files",
        "traces": "traces",
        "record-files": "record_files",
        "paint": "paint",
        "painting": "painting",
        "job": "control",
        "adopt": "adopt",
        "share": "share",
    }

    async def post(request: Request):
        action = request.path_params["action"]
        kind = request.headers.get("content-type", "").split(";")[0].lower().strip()
        # 浏览器先从 info 建立匿名空间。若站点 Cookie 被屏蔽，写入后无法找回或撤销。
        controlled = (
            action in contributions or action in personal_actions or action in ("upload", "material")
        )
        if (
            controlled
            and action not in {"plans", "preview"}
            and request.headers.get("x-image-browser") == "1"
            and not SPACE.fullmatch(request.cookies.get("ic_space", ""))
        ):
            return error("请允许此站点保存 Cookie 后刷新，再试一次。仍可浏览、检索和导出文字。", 403)
        if action in ("upload", "material"):
            if kind != "multipart/form-data":
                return error("请提交一张图片和基本信息", 415)
            async with request.form(max_files=1, max_fields=2, max_part_size=32000) as fields:
                image = fields.get("image")
                if not isinstance(image, UploadFile):
                    raise ValueError("请选择一张图片")
                raw = await image.read(MAX_FILE + 1)
                if action == "material":
                    result = await asyncio.to_thread(
                        materials.upload, studio.db, workspace(request), raw
                    )
                    return remember(request, JSONResponse(result))
                metadata = fields.get("note")
                if not isinstance(metadata, str):
                    raise ValueError("请选择图片并填写标题")
                body = json.loads(metadata)
                if not isinstance(body, dict):
                    raise ValueError("请填写有效的图片信息")
                result = await asyncio.to_thread(library.write_note, body, raw, space=workspace(request))
                return remember(request, JSONResponse(result))
        handler = None
        if action in actions:
            handler = partial(actions[action], space=workspace(request))
        elif action in contributions:
            handler = partial(contributions[action], space=workspace(request))
        elif action in personal_actions:
            handler = getattr(studio.in_space(workspace(request)), personal_actions[action])
        if not handler:
            return error("没有这个入口", 404)
        if kind != "application/json":
            return error("请提交 JSON 对象", 415)
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("请提交有效的对象")
        result = await asyncio.to_thread(handler, body)
        if action == "record-files":
            size = result.seek(0, 2)
            result.seek(0)
            return remember(
                request,
                StreamingResponse(
                    iter(partial(result.read, 256 * 1024), b""),
                    background=BackgroundTask(result.close),
                    media_type="application/zip",
                    headers={
                        "Content-Length": str(size),
                        "Content-Encoding": "identity",
                        "Cache-Control": "private, no-store",
                        "Content-Disposition": 'attachment; filename="project-records.zip"',
                    },
                ),
            )
        if action == "render-files":
            return remember(
                request,
                Response(
                    result,
                    media_type="application/zip",
                    headers={
                        "Cache-Control": "private, no-store",
                        "Content-Disposition": 'attachment; filename="image-input.zip"',
                    },
                ),
            )
        return remember(request, JSONResponse(result))

    async def failure(request, exc):
        if isinstance(exc, materials.UnavailablePhoto):
            return JSONResponse(
                {
                    "error": "有照片在当前浏览器中不可用，请移除后重新添加。已输入的文字会保留。",
                    "code": "material_missing",
                },
                status_code=404,
                headers={"Cache-Control": "no-store"},
            )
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
            "/api/roles",
            "/api/role/{key}",
            "/api/photo/{key:path}",
            "/api/method/{key}",
            "/api/plan/{key}",
            "/api/material/{key}",
            "/api/art/{key}",
            "/api/attachment/{key}",
            "/api/example/{asset}",
            "/api/share/{key}",
        )
    ]
    routes.append(Route("/api/{action}", post, methods=["POST"]))
    app = Starlette(
        routes=routes,
        exception_handlers={e: failure for e in (*ERRORS, RecursionError)},
        max_body_size=UPLOAD_LIMIT,
    )
    app.router.redirect_slashes = False
    return Gateway(GZipMiddleware(app, minimum_size=4096, compresslevel=4), tools)


def main():
    os.umask(0o077)
    host = os.environ.get("GALLERY_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "3395"))
    if host not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("请配置本机监听地址")
    # 在图库索引启动期间预检登录，不创建模型任务。
    threading.Thread(target=codex_client.health, name="codex-start", daemon=True).start()
    runtime = Runtime(database())
    try:
        studio = current_studio(runtime)
        resources()
        app = create_app(studio)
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
