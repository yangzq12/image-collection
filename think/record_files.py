"""按一次真实委托导出岗位记录，保留输入顺序，用散列去重原图。离线页面不请求网络。"""

import json
import zipfile
from html import escape
from tempfile import SpooledTemporaryFile

import recording
from storage import Busy

HEAD = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>创作记录 · 图片知识库</title>
<style>
*{box-sizing:border-box}html{color:#202636;background:#f5f6fa;font:16px/1.72 system-ui,sans-serif;overflow-wrap:anywhere}
body{margin:0 auto;padding:32px 16px 112px;max-width:950px}h1,h2,h3,summary{line-height:1.45}
h1{font-size:29px}h2{font-size:21px}h3{font-size:16px;margin-top:1.8em}
nav,article{background:white;border:1px solid #dde0e8;border-radius:18px;padding:clamp(15px,3vw,32px);margin:18px 0}
nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr));gap:8px}
summary{cursor:pointer;color:#37489a}a{color:#384baf;text-underline-offset:4px}small,p{color:#535f78}
pre{white-space:pre-wrap;font:14px/1.7 ui-monospace,monospace;background:#f4f5f9;padding:14px;border-radius:10px}
figure{margin:10px 0;display:grid;grid-template-columns:100px 1fr;gap:15px;align-items:center}
figure img{display:block;width:100%;height:100px;object-fit:contain;border-radius:7px;background:#f2f3f6}
figure.out{grid-template-columns:auto}figure.out img{height:auto;width:min(100%,460px)}
details{margin:16px 0}article>footer{text-align:right}
</style>
<body id="top"><small>图片知识库　/　离线存档</small><h1>创作记录</h1>
<p>按派工顺序列出。本页包含此次提交的资料与图片，请谨慎转发。图片可点开查看原文件。</p>
<p><a href="records.json">完整记录</a>　<a href="files.json">附件对应表</a>　
按两份文件内相同的 calls 数组下标核对。临时会话号和机器目录已省略，文件名按发送顺序列出。</p>
"""


def pretty(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def code(value):
    return "<pre>" + escape(value) + "</pre>"


def figure(path, info, *, output=False):
    caption = "交付原图" if output else f"图 {info['index']} · {info['label']}　{info['use']}"
    size = f"{info['width']} × {info['height']} · {info['mimeType']}"
    return (
        f'<figure class="{"out" if output else "in"}"><a href="{path}">'
        f'<img loading="lazy" alt="{escape(caption)}" src="{path}"></a>'
        f"<figcaption>{escape(caption)}<br><small>{escape(size)}</small></figcaption></figure>"
    )


def article(num, call, files):
    name = f"{num:02d}　{call['title']}" + (f"　· 方向 {call['path']}" if call["path"] else "")
    model = call.get("model") or ("站内程序" if call["kind"] == "program" else "未记录模型")
    status = {
        "done": "已完成",
        "running": "执行中",
        "invalid": "格式未通过",
        "rejected": "退回修正",
        "interrupted": "已中断",
    }.get(call["state"], "未完成")
    stamp = f"{model}　·　第 {call['pass']} 轮　第 {call['attempt']} 次　·　{status}"
    content = [
        f'<article id="r{num}"><small>{escape(stamp)}</small><h2>{escape(name)}</h2><h3>输入</h3>'
    ]
    if call["kind"] == "codex":
        for item, link in zip(call["images"], files["images"], strict=True):
            content.append(figure(link["path"], item))
        content.append(code(call["request"]["turn/start"]["input"][0]["text"]))
    elif call["request"] is None:
        content.append("<p>这次执行早于完整归档，未保留输入。</p>")
    else:
        content.append(code(pretty(call["request"])))
    content.append("<h3>输出</h3>")
    if files.get("output"):
        content.append(figure(files["output"], call["response"], output=True))
    elif call["response"] is not None:
        content.append(code(pretty(call["response"])))
    else:
        content.append("<p>" + escape(call.get("issue") or "本次没有已归档的交付。") + "</p>")
    if call.get("adjusted"):
        content.append("<h3>程序整理后的字段</h3>" + code(pretty(call["adjusted"])))
    content.extend(
        [
            "<details><summary>完整记录与请求字段</summary>",
            code(pretty(call)),
            '</details><footer><a href="#top">返回目录 ↑</a></footer></article>',
        ]
    )
    return f'<a href="#r{num}">{escape(name)}</a>', "".join(content)


def archive(records, read):
    """read 只接收服务端查询到的条目。核对实际字节后才加入包，避免导出错图或占位文件。"""
    out = SpooledTemporaryFile(max_size=8 * 1024**2)
    written = set()
    links, contents, mapping = [], [], []

    try:
        with zipfile.ZipFile(out, "w") as z:

            def attach(call, info, position):
                ext = {"image/png": "png", "image/webp": "webp"}[info["mimeType"]]
                ref = f"images/{info['sha256']}.{ext}"
                if ref not in written:
                    data = read(call, info, position)
                    if recording.describe(data) != {
                        k: info[k] for k in ("sha256", "bytes", "mimeType", "width", "height")
                    }:
                        raise Busy("图片与派工记录不一致，无法导出。请检查素材。")
                    z.writestr(ref, data)
                    written.add(ref)
                return ref

            for number, call in enumerate(records["calls"], 1):
                files = {"images": []}
                position = 0
                for item in call["images"]:
                    if item["kind"] == "guide":
                        position += 1
                    path = attach(call, item, position)
                    files["images"].append({"index": item["index"], "file": item["file"], "path": path})
                if call["role"] == "paint" and (call["response"] or {}).get("kind") == "image":
                    files["output"] = attach(call, call["response"], 0)
                mapping.append(files)
                link, content = article(number, call, files)
                links.append(link)
                contents.append(content)
            page = HEAD + "<nav>" + "".join(links) + "</nav>" + "".join(contents) + "</body></html>"
            for name, text in (
                ("records.json", pretty(records)),
                ("files.json", pretty({"version": 1, "calls": mapping})),
                ("index.html", page),
            ):
                z.writestr(name, text, compress_type=zipfile.ZIP_DEFLATED)
        out.seek(0)
        return out
    except BaseException:
        out.close()
        raise
