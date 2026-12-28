"""第二阶段的唯一生图渠道。模型、路径、图序和请求字段在用户确认前固定。"""

import asyncio
import base64
import binascii
import ipaddress
import json
import os
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit

import httpx2

MODEL = "gpt-image-2.6-ext"
BASE = "https://www.97api.com/v1"
ENV = Path(__file__).resolve().parents[1] / ".env"
TIMEOUT = 420
MAX_INPUTS = 6
MAX_IMAGE = 36 * 1024 * 1024
MAX_RESPONSE = 52 * 1024 * 1024
# 97API 的 2.6 Ext 档位使用离散尺寸。不能把别的型号或通用接口示例的尺寸套在此模型上。
SIZES = {
    "1:1": "1254x1254",
    "3:4": "1086x1448",
    "4:3": "1448x1086",
    "2:3": "1024x1536",
    "3:2": "1536x1024",
    "4:5": "1122x1402",
    "5:4": "1402x1122",
    "9:16": "941x1672",
    "16:9": "1672x941",
}
ISSUES = {
    "disabled": "本站未启用 97API 生图。仍可复制提示词或下载输入包。",
    "configuration": "本站的 97API 生图配置不完整。仍可复制提示词或下载输入包。",
    "authorization": "97API 未授权本次生图，请联系维护者核对生图密钥和模型权限。",
    "balance": "97API 生图额度不足。请补充额度或下载输入包。",
    "limit": "97API 当前达到调用限制，未自动重试。请稍后再试。",
    "request": "97API 未接受本次输入，请检查内容、画幅和附件后再确认。",
    "network": "未收到 97API 的完整回复。请求可能已计费，请核对后再决定是否重试。",
    "timeout": "等待 97API 返回超时。请求可能已计费，请核对后再决定是否重试。",
    "output": "97API 未返回可保存的图片。请求可能已计费，请核对后再决定是否重试。",
    "download": "未能取回 97API 的成图，服务可能已计费。未重新提交生图。",
    "mismatch": "生图输入已变化。请重新预览并确认。",
}


class ImageError(RuntimeError):
    """仅允许向网页或归档提供由本站维护的提示。"""

    def __init__(self, code):
        super().__init__(ISSUES[code])


def config():
    if os.environ.get("THINK_DISABLE_97API") == "1":
        raise ImageError("disabled")
    settings = {"API97_BASE_URL": BASE, "API97_IMAGE_KEY": ""}
    try:
        if ENV.is_file():
            for line in ENV.read_text(encoding="utf-8-sig").splitlines():
                name, sep, value = line.strip().removeprefix("export ").partition("=")
                name = name.strip()
                if sep and name in settings:
                    value = value.strip()
                    if len(value) > 1 and value[0] in ("'", '"') and value[0] == value[-1]:
                        value = value[1:-1]
                    settings[name] = value
    except (OSError, UnicodeError):
        raise ImageError("configuration") from None
    base = os.environ.get("API97_BASE_URL", settings["API97_BASE_URL"]).strip().rstrip("/")
    key = os.environ.get("API97_IMAGE_KEY", settings["API97_IMAGE_KEY"]).strip()
    # 此密钥只允许经 TLS 提交到已选定的 97API 站点。浏览器、提示词与归档均不能指定去向。
    if base != BASE or not re.fullmatch(r"[\x21-\x7e]{1,1024}", key):
        raise ImageError("configuration")
    return key


def status():
    try:
        config()
    except ImageError:
        ready = False
    else:
        ready = True
    return {"provider": "97API", "model": MODEL, "ready": ready}


def policy():
    return {"client": "97API", "model": MODEL, "tools": [], "skills": [], "timeoutSeconds": TIMEOUT}


def request_fields(text, ratio, count):
    """公开与实际发送相同的非鉴权参数。表单字段按字符串保存，JSON 中的 n 是数字。"""
    if (
        type(count) is not int
        or not 0 <= count <= MAX_INPUTS
        or ratio not in SIZES
        or not isinstance(text, str)
        or not text.strip()
    ):
        raise ImageError("mismatch")
    edit = count > 0
    fields = {
        "model": MODEL,
        "prompt": text,
        "size": SIZES[ratio],
        "n": "1" if edit else 1,
        "quality": "high",
    }
    if edit:
        fields["complexity"] = "high"
    else:
        fields["aspect_ratio"] = ratio
    return {
        "method": "POST",
        "url": BASE + ("/images/edits" if edit else "/images/generations"),
        "contentType": "multipart/form-data" if edit else "application/json",
        "fields": fields,
        "files": [
            {"field": "image[]", "file": f"product-{i + 1}.webp", "mimeType": "image/webp"}
            for i in range(count)
        ],
    }


def build_request(packet, photos, secret):
    # 请求体只能使用重新推导的字段。不能改模型、丢掉附件、替换地址或增大出图数。
    if packet.get("kind") != "api97":
        raise ImageError("mismatch")
    saved = packet["request"]
    spec = request_fields(saved.get("fields", {}).get("prompt"), packet["ratio"], len(photos))
    if saved != spec or type(saved["fields"]["n"]) is not type(spec["fields"]["n"]):
        raise ImageError("mismatch")
    headers = {
        "Authorization": "Bearer " + secret,
        "Accept": "application/json",
        "Accept-Encoding": "identity",
    }
    if not photos:
        return httpx2.Request("POST", spec["url"], headers=headers, json=spec["fields"])
    files = [
        (entry["field"], (entry["file"], raw, entry["mimeType"]))
        for entry, raw in zip(spec["files"], photos, strict=True)
    ]
    return httpx2.Request("POST", spec["url"], headers=headers, data=spec["fields"], files=files)


async def receive(transport, request, *, image=False):
    """只发送一次，不跟跳转，不写带签名的图片链接到 HTTP 访问日志。"""
    limit = MAX_IMAGE if image else MAX_RESPONSE
    failed = "download" if image else "output"
    response = await transport.handle_async_request(request)
    try:
        if response.status_code != 200:
            status = response.status_code
            if image:
                raise ImageError("download")
            if status in (401, 403):
                raise ImageError("authorization")
            if status == 402:
                raise ImageError("balance")
            if status == 429:
                raise ImageError("limit")
            if status in (408, 504):
                raise ImageError("timeout")
            raise ImageError("request" if 400 <= status < 500 else "network")
        body = bytearray()
        async for part in response.aiter_raw():
            if len(body) + len(part) > limit:
                raise ImageError(failed)
            body.extend(part)
        if not body:
            raise ImageError(failed)
        return bytes(body)
    finally:
        await response.aclose()


def decode(payload):
    try:
        data = json.loads(payload)
    except (ValueError, RecursionError):
        raise ImageError("output") from None
    if not isinstance(data, dict) or data.get("error") or not isinstance(data.get("data"), list):
        raise ImageError("output")
    for row in data["data"]:
        if not isinstance(row, dict):
            continue
        encoded = row.get("b64_json")
        if isinstance(encoded, str) and encoded:
            value = re.sub(r"^data:image/(?:png|webp|jpe?g);base64,", "", encoded.strip(), flags=re.I)
            try:
                raw = base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error):
                raise ImageError("output") from None
            if not 0 < len(raw) <= MAX_IMAGE:
                raise ImageError("output")
            return raw
        if isinstance(row.get("url"), str) and row["url"]:
            return row["url"]
    raise ImageError("output")


async def result_request(link):
    """只接受公网 HTTPS 图片地址，锁定已解析的 IP，并按原主机名校验 TLS。"""
    if len(link) > 16384 or re.search(r"[\x00-\x20\\\x7f]", link):
        raise ImageError("download")
    try:
        parsed = urlsplit(link)
        host = parsed.hostname
        if (
            parsed.scheme != "https"
            or not host
            or parsed.port not in (443, None)
            or "@" in parsed.netloc
            or parsed.fragment
            or not re.fullmatch(r"[A-Za-z0-9.-]+", host)
        ):
            raise ImageError("download")
        url = httpx2.URL(link)
        if url.host != host:
            raise ImageError("download")
        answers = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = [ipaddress.ip_address(item[4][0]) for item in answers]
        if not ips or any(
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_loopback
            or ip.is_link_local
            or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))
            for ip in ips
        ):
            raise ImageError("download")
        chosen = min(ips, key=lambda ip: ip.version)
        return httpx2.Request(
            "GET",
            url.copy_with(host=str(chosen)),
            headers={"Host": host, "Accept": "image/*", "Accept-Encoding": "identity"},
            extensions={"sni_hostname": host},
        )
    except (OSError, ValueError, httpx2.InvalidURL):
        raise ImageError("download") from None


async def submit(packet, photos, secret, event):
    request = build_request(packet, photos, secret)
    # 独立连接，不继承系统代理和 Cookie，不复用密钥下载成图。
    async with httpx2.AsyncHTTPTransport(trust_env=False, retries=0) as transport:
        event("drawing")
        result = decode(await receive(transport, request))
        event("finishing")
        if isinstance(result, bytes):
            return result
        if secret in result:
            raise ImageError("download")
        try:
            return await receive(transport, await result_request(result), image=True)
        except (httpx2.HTTPError, OSError):
            raise ImageError("download") from None


async def run(packet, photos, check, event):
    async with asyncio.timeout(TIMEOUT):
        check()
        task = asyncio.create_task(submit(packet, photos, config(), event))
        try:
            while not task.done():
                check()
                await asyncio.wait([task], timeout=0.25)
            check()
            return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def draw(packet, photos, *, check, event):
    """由生图队列在独立线程调用。停止只取消本机等待，不能撤销渠道已接受的订单。"""
    try:
        return asyncio.run(run(packet, photos, check, event))
    except (TimeoutError, httpx2.TimeoutException):
        raise ImageError("timeout") from None
    except (OSError, httpx2.HTTPError, httpx2.InvalidURL):
        raise ImageError("network") from None
