"""图片知识库的智能体接口。可由平台托管，也可由客户端按需以 stdio 运行。"""

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import handoff
from catalog import Catalog
from codex_client import ProviderError
from image_api import ImageError
from mcp.server import MCPServer
from net import DATA
from pydantic import StrictBool
from runtime import Busy, Runtime
from storage import pack
from studio import Studio, identifier

MAX_BODY = 256 * 1024
ERRORS = (ValueError, KeyError, Busy, ProviderError, ImageError)


def database():
    return Path(os.environ.get("THINK_DATABASE") or DATA / "platform.sqlite3")


def current_studio(runtime):
    uploads = Path(os.environ["UPLOAD_DIR"]) if os.environ.get("UPLOAD_DIR") else None
    return Studio(Catalog(runtime, uploads=uploads))


def describe(exc):
    if isinstance(exc, KeyError):
        return "没有找到对应记录", 404
    if isinstance(exc, Busy):
        return str(exc), 409
    if isinstance(exc, (ProviderError, ImageError)):
        return str(exc), 503
    return str(exc)[:300], 400


def pack_result(value):
    """分步接口只有文字。向调用方提供与网页相同的可直接复制的完整输入。"""
    if value.get("done") and value.get("story") and len(value.get("ideas", [])) == 1:
        sheet = value["ideas"][0]["制图"]
        if not sheet.get("references"):
            packet = handoff.compose(
                {"sheet": sheet, "ratio": sheet["ratio"], "products": [], "note": ""}, [], []
            )
            value = {
                **value,
                "model_input": {
                    "text": handoff.prompt(packet),
                    "images": [],
                    "ratio": packet["ratio"],
                    "request": packet["request"],
                },
            }
    return pack(value)


def agent(studio):
    library = studio.library
    rt = studio.rt
    app = MCPServer(
        "图片知识库",
        instructions="按画面需求找案例和设计方法，完成可交付的画面方案。默认不调用外部模型。",
    )

    @app.tool(structured_output=False)
    def find_references(query: str, limit: int = 8, offset: int = 0, method: str = "") -> str:
        """检索图片和方法，返回本机案例编号。可用方法编号筛选。不会把原图发给模型。"""
        try:
            results = library.search(query, limit=limit, offset=offset, method=method)
            matches = library.find_methods(query, pictures=results["pictures"])[:6]
            return pack(
                {**results, "methods": [{k: v for k, v in r.items() if k != "cover"} for r in matches]}
            )
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    @app.tool(structured_output=False)
    def open_reference(key: str) -> str:
        """按图片编号查看观察、可见证据与方法，或按方法编号查看原理、先问、做法和案例。"""
        try:
            return pack(library.detail(key) if "/" in key else library.method(key))
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    @app.tool(structured_output=False)
    async def think(
        topic: str,
        codex: StrictBool = False,
        methods: list[str] | None = None,
        token: str = "",
        ratio: str = "",
    ) -> str:
        """按需求逐岗完善同一张画面稿，交付可供生图使用的提示词，不生图。默认返回当前步骤，后续使用 think_step。完成后直接取 model_input 的 text。request 是供用户另行确认的无密钥 97API 请求，不自动发送。
        仅在用户同意后传 codex=true，以服务器已登录的 ChatGPT 运行独立岗位，使用其额度。此工具只发文字。
        ratio 为宽高比，可留空，也可填 1:1、3:4、16:9 等站点画幅。
        methods 最多指定三种优先方法。token 为 32 位小写十六进制幂等编号。"""
        try:
            opts = {
                "focus": methods or [],
                "ratio": ratio,
            }
            token = identifier(token) if token else secrets.token_hex(16)
            if not codex:
                return pack_result(rt.guide(topic, 1, token, **opts))
            job = await asyncio.to_thread(rt.start, topic, 1, token, wait=True, **opts)
            return pack_result(job["result"] if job["state"] == "done" else job)
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    @app.tool(structured_output=False)
    def think_step(session: str, answers: str = "", revision: str = "") -> str:
        """读取或提交当前步骤，不调用模型。提交时填写任务 id 对应答案的 JSON 字符串，并原样传回 revision。
        一次只提交一个岗位的结果。按当前任务的 rules、input 和 schema 交付，story 中保留画面稿变化。"""
        try:
            if not answers:
                return pack_result(rt.sheet(session))
            if len(answers.encode()) > MAX_BODY:
                raise ValueError("本步文字过长")
            data = json.loads(answers)
            if not isinstance(data, dict) or not revision:
                raise ValueError("请提供答案对象和本轮 revision")
            return pack_result(rt.sheet(session, answers=data, revision=revision))
        except RecursionError:
            return pack({"error": "输入嵌套太深"})
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    @app.tool(structured_output=False)
    def think_select(session: str, number: int) -> str:
        """记录是否采纳本次提示词，1 采纳，0 撤销。"""
        try:
            return pack(rt.select(session, number))
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    @app.tool(structured_output=False)
    def save_plan(
        topic: str,
        picture: str,
        line: str = "",
        design: str = "",
        confirm: str = "",
        title: str = "",
        images: list[str] | None = None,
        methods: list[str] | None = None,
        ratio: str = "",
    ) -> str:
        """仅在用户要求保存时调用。返回只读链接，持有链接的访问者可以另存方案。"""
        try:
            plan = studio.save(
                dict(
                    topic=topic,
                    picture=picture,
                    title=title,
                    line=line,
                    design=design,
                    confirm=confirm,
                    methods=methods or [],
                    images=images or [],
                    ratio=ratio,
                )
            )
            link = studio.share({**plan, "publish": True})
            return pack({"id": plan["id"], "route": "/#share/" + link["key"]})
        except ERRORS as exc:
            return pack({"error": describe(exc)[0]})

    return app


if __name__ == "__main__":
    os.umask(0o077)
    runtime = Runtime(database())
    try:
        agent(current_studio(runtime)).run()
    finally:
        runtime.close()
