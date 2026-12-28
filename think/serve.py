"""图片思路 MCP 服务。默认 stdio。带端口启动时只听 127.0.0.1。
网页只通过已有的密码保护入口访问一组选定的 JSON 路由。
"""
import asyncio
import json
from pathlib import Path
import sys
import threading
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp.server import MCPServer
from starlette.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from llm import ProviderError
from net import Net
from runtime import Busy, Runtime
from storage import pack
from trial import preference
from editor import EditorialRuntime

app = MCPServer("图片思路", instructions="给出一段做图需求，获得一至三套独立的创意、元素与画面设计。")
BOX = {}
LOCK = threading.Lock()
MAX_BODY = 128 * 1024


def runtime():
    with LOCK:
        if "runtime" not in BOX:
            BOX["runtime"] = Runtime()
        return BOX["runtime"]


def trials():
    main = runtime()
    with LOCK:
        if "trial" not in BOX:
            BOX["trial"] = EditorialRuntime(main.store.file)
        return BOX["trial"]


def describe_error(exc):
    if isinstance(exc, KeyError):
        return str(exc.args[0]), 404
    if isinstance(exc, Busy):
        return str(exc), 409
    if isinstance(exc, ProviderError):
        return str(exc), 503
    return str(exc)[:300], 400


ERRORS = (KeyError, ValueError, Busy, ProviderError)


@app.tool(structured_output=False)
async def think(topic: str, n: int = 3) -> str:
    """用 97API gpt-6.1-sol 从题目写出 1–3 条完整图片思路。会产生语言接口费用。
    topic 用一两句话描述要做什么图、给谁看、有哪些已知事实和想说的一件事。
    每条返回创意、关键元素、画面表现、可直接交付的制作说明。挑一条完整使用，不拼接。
    交稿核对按顺序列出原文、待核资料与同题相同短句，仅供人工复核，不入画。
    同题再问会尝试新的设计。若要自己填写并免接口费用，改用 think_open 和 think_step。"""
    rt = runtime()
    try:
        job = await asyncio.to_thread(rt.start, topic, n, wait=True)
        if job["state"] != "done":
            return pack({"error": job["error"] or "写作已停止", "任务": job["token"], "会话": job["session"]})
        r = job["result"]
        return pack({"题目": r["topic"], "会话": r["session"], "审题": r["read"],
                     "思路": r["ideas"], "没出成的": r["dropped"], "交稿核对": r.get("preflight")})
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0], "可改用": ["think_open", "think_step"]})


@app.tool(structured_output=False)
def think_search(topic: str, n: int = 3, layer: str = "", prioritize: bool = False) -> str:
    """从需求找可用方法和适用依据。不产生模型费用，不建会话或记功。
    topic 最多 800 字，n 为每层 1–8 条。layer 留空返回三层，或选创意、元素、表现。
    prioritize 设为 true 时优先展示至多两个命中适用词的条目。返回中的历史例子只用来理解做法，
    不可当成本题已知信息。要写完整方案可用 think_open 开启分步。"""
    try:
        return pack(runtime().find_methods(topic, n, layer, prioritize))
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


@app.tool(structured_output=False)
def think_open(topic: str, n: int = 3) -> str:
    """自行写作的第一步，服务不调用模型。给题目和期望的 1–3 条思路，获得 session 和审题任务。
    每步分别看 tasks 中的 rules、input、schema，为各任务写答案交给 think_step。
    程序选择岗位和知识，依次经过审题、创意、元素、表现。"""
    try:
        return pack(runtime().flow.open(topic, n))
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


@app.tool(structured_output=False)
def think_step(session: str, answers: str = "") -> str:
    """提交一步的答案。answers 是一个 JSON 对象的字符串，键为任务 id，值为符合该任务 schema 的对象。
    有 errors 时仍在原步骤，按提示修正后重交。done 为 true 时从 ideas 中选一条使用。
    只传 session 可取回当前题目，或接手失败、已停止的自动任务。服务本身不会调用模型。
    交稿前看 preflight，按编号核实提示，不把提示和同题旧稿印上画面。用编号交给 think_feedback 记下采纳结果。"""
    if len(answers) > MAX_BODY:
        return pack({"error": "提交的答案太长"})
    try:
        return pack(runtime().step(session, json.loads(answers) if answers.strip() else None))
    except (json.JSONDecodeError, RecursionError):
        return pack({"error": "answers 需要是合法的 JSON 文本"})
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


@app.tool(structured_output=False)
def think_feedback(idea: str, good: bool | None) -> str:
    """对一条已完成思路投票。idea 传思路编号。good 为 true 表示采纳，false 表示放弃，null 撤销。
    同一条只保留一票，可以改票。评价影响相关岗位、做法与连接。"""
    try:
        return pack(runtime().flow.feedback(idea, good))
    except ERRORS as exc:
        return pack({"ok": False, "error": describe_error(exc)[0]})


@app.tool(structured_output=False)
async def think_v6(topic: str, n: int = 3, paid: bool = False, steady: int = 0, fresh: int = 0) -> str:
    """独立试用第六版，默认免费开启分步任务。三稿通常一稳两奇，说明题直接用图形标注和版式。
    明确 paid=true 才会用 97API gpt-6.1-sol 付费撰写、逐稿盲读、核对与优选，共用总额度。
    steady 和 fresh 可给本人的两类实际采用次数，只计算两类都交了的题。试用历史与正式版隔离。"""
    try:
        profile = preference({"steady": steady, "fresh": fresh})
        rt = trials()
        if not paid:
            step = rt.flow.open(topic, n, profile=profile)
            return pack(rt.sheet(step["session"]))
        job = await asyncio.to_thread(rt.start, topic, n, wait=True, profile=profile)
        return pack(job["result"] if job["state"] == "done" else job)
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


@app.tool(structured_output=False)
def think_v6_step(session: str, answers: str = "", revision: str = "") -> str:
    """免费读取或提交第六版任务。answers 留空读取，否则传任务 id 到答案的 JSON 字符串。
    提交时原样带上上一步返回的 revision，防止重复提交。修改后的第二次盲读、核对必须带轮次。
    盲读须把每个任务独立交给未看到题目和其他稿件的读者，只给该任务的规则、输入与格式。
    外接模式由调用者负责上下文隔离。没有独立读者时不要把自查称为盲读。"""
    try:
        if len(answers.encode("utf-8")) > MAX_BODY:
            raise ValueError("提交内容过大")
        submitted = json.loads(answers) if answers else None
        if answers and not isinstance(submitted, dict):
            raise ValueError("请提交任务 id 对应的 JSON 对象")
        rt = trials()
        if submitted is None:
            return pack(rt.sheet(session))
        if revision:
            return pack(rt.sheet(session, revision=revision, answers=submitted))
        # 初版 MCP 调用方没有轮次。重复阶段的任务名相同，必须确认是新一轮的回答。
        with rt.store.transaction():
            step = rt.sheet(session)
            if step["revision"] in {"盲读-2","核对-2"}:
                raise Busy("请读取当前任务，将本轮 revision 随答案提交")
            return pack(rt.sheet(session, revision=step["revision"], answers=submitted))
    except RecursionError:
        return pack({"error": "输入嵌套太深"})
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


@app.tool(structured_output=False)
def think_v6_select(session: str, number: int) -> str:
    """反馈第六版交稿，用原始路径号 1–3 选定唯一采用稿，0 撤回。改选不把其他稿判负。
    结果中 preference 仅当稳和奇两类都实际交付时给出，供本人下一题累计。"""
    try:
        return pack(trials().select(session, number))
    except ERRORS as exc:
        return pack({"error": describe_error(exc)[0]})


def experimental(path, body, params, query):
    rt = trials()
    if path == "/trial-guide":
        return rt.guide(body.get("topic"), body.get("n", 3), body.get("token"), profile=body.get("profile"))
    if path.startswith("/trial-guide/"):
        return rt.sheet(params["sid"])
    if path == "/trial-submit":
        if not body.get("revision") or not isinstance(body.get("answers"),dict):
            raise ValueError("请提交轮次与对应答案")
        return rt.sheet(body.get("session"), revision=body["revision"], answers=body["answers"])
    if path.startswith("/trial-series/"):
        return rt.series(params["sid"], int(query["offset"]) if "offset" in query else None)
    if path == "/trial-recent":
        return rt.recent(24, int(query.get("offset", 0)))
    if path.startswith("/trial-job/"):
        return rt.status(params["token"])
    if path.startswith("/trial-result/"):
        r = rt.step(params["sid"])
        if not r["done"]:
            raise Busy("试用稿仍未写完")
        return r
    if path == "/trial-select":
        return rt.select(body.get("session"), body.get("number"))
    if path == "/trial-stop":
        return rt.stop(body.get("token"))
    if path in ("/trial-create", "/trial-retry"):
        if not body.get("token") or body.get("paid") is not True:
            raise ValueError("试用写作需要任务标识与明确的付费选择")
        if path == "/trial-create":
            return rt.start(body.get("topic"), body.get("n", 3), body["token"], profile=body.get("profile"))
        return rt.retry(body["token"])
    raise KeyError("没有这个试用入口")


def custom(path, body, params, query):
    rt = runtime()
    if path.startswith("/trial-"):
        return experimental(path, body, params, query)
    if path == "/health":
        result = rt.health()
        lab = trials()
        result["trial"] = {"items": len(lab.flow.net.items), "active": len(lab.active())}
        result["active"] += result["trial"]["active"]
        return result
    if path == "/net":
        return rt.network()
    if path == "/find-methods":
        if body.keys() - {"topic", "n", "layer", "prioritize"}:
            raise ValueError("检索只接收需求、条数、层级和排序方式")
        return rt.find_methods(body.get("topic"), body.get("n", 5), body.get("layer", ""), body.get("prioritize", False))
    if path.startswith("/guide/"):
        return rt.sheet(params["sid"])
    if path == "/guide":
        return rt.guide(body.get("topic"), body.get("n", 3), body.get("token"))
    if path == "/guide-step":
        if not body.get("stage") or body.get("answers") is None:
            raise ValueError("请提供阶段与本步答案")
        return rt.sheet(body.get("session"), stage=body["stage"], answers=body["answers"])
    if path == "/recent":
        return rt.recent(int(query.get("limit", 24)), int(query.get("offset", 0)))
    if path.startswith("/series/"):
        return rt.series(params["sid"], int(query["offset"]) if "offset" in query else None)
    if path.startswith("/result/"):
        r = rt.step(params["sid"])
        if not r["done"]:
            raise Busy("这次写作还未完成")
        return r
    if path.startswith("/job/"):
        return rt.status(params["token"])
    if path == "/open":
        return rt.flow.open(body.get("topic"), body.get("n", 3), body.get("key"))
    if path == "/submit":
        return rt.step(body.get("session"), body.get("answers"))
    if path == "/credit":
        if "good" not in body:
            raise ValueError("请明确提交评价，撤销时传 null")
        return rt.flow.feedback(body.get("idea"), body["good"])
    if path == "/create":
        if not body.get("token"):
            raise ValueError("请提供任务标识")
        return rt.start(body.get("topic"), body.get("n", 3), body["token"])
    if path == "/retry":
        return rt.retry(body.get("token"))
    if path == "/stop":
        return rt.stop(body.get("token"))
    if path == "/reload":
        with rt.store.transaction():
            if rt.active():
                raise Busy("有正在进行的写作，稍后再重新加载知识")
            rt.flow.net = Net(store=rt.store)
        return rt.health()
    raise KeyError("没有这个入口")


async def endpoint(request):
    body = {}
    if request.method == "POST":
        if request.headers.get("content-type", "").split(";")[0].lower().strip() != "application/json":
            return JSONResponse({"error": "只接收 JSON"}, 415)
        try:
            data = bytearray()
            async for chunk in request.stream():
                if len(data) + len(chunk) > MAX_BODY:
                    return JSONResponse({"error": "提交内容过大"}, 413)
                data.extend(chunk)
            body = json.loads(data)
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return JSONResponse({"error": "请提交 JSON 对象"}, 400)
    try:
        value = await asyncio.to_thread(custom, request.url.path, body, request.path_params, request.query_params)
        return JSONResponse(value, headers={"Cache-Control": "no-store"})
    except ERRORS as exc:
        message, code = describe_error(exc)
        return JSONResponse({"error": message}, code)


for verb, paths in [
    ("GET", ("/health", "/net", "/recent", "/job/{token}", "/result/{sid}", "/guide/{sid}", "/series/{sid}",
             "/trial-recent", "/trial-series/{sid}", "/trial-result/{sid}", "/trial-job/{token}", "/trial-guide/{sid}")),
    ("POST", ("/open", "/submit", "/credit", "/create", "/retry", "/stop", "/reload", "/guide", "/guide-step", "/find-methods",
              "/trial-create", "/trial-retry", "/trial-stop", "/trial-select", "/trial-guide", "/trial-submit")),
]:
    for route in paths:
        app.custom_route(route, methods=[verb], name=route.strip("/").split("/")[0])(endpoint)


class LocalOrigins:
    """本机工具和网页代理不需要跨站访问。"""
    def __init__(self, wrapped):
        self.wrapped = wrapped

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers", []))
            origin = headers.get(b"origin")
            if origin:
                try:
                    ref = urlsplit(origin.decode("ascii"))
                    if ref.scheme != "http" or ref.netloc.encode() != headers.get(b"host"):
                        raise ValueError
                except (ValueError, UnicodeError):
                    return await JSONResponse({"error": "不接受跨站访问"}, 403)(scope, receive, send)
        await self.wrapped(scope, receive, send)


def local_app():
    server = app.streamable_http_app(host="127.0.0.1", max_request_body_size=MAX_BODY, max_sessions=256)
    return TrustedHostMiddleware(LocalOrigins(server), allowed_hosts=["127.0.0.1", "localhost"], www_redirect=False)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        rt = runtime()
        try:
            uvicorn.run(local_app(), host="127.0.0.1", port=int(sys.argv[1]), access_log=False)
        finally:
            if "trial" in BOX:
                BOX["trial"].close()
            rt.close()
    else:
        app.run()
