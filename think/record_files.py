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
h1,h2,h3,h4,p,dl,dd{margin:0}p+*,h2+p,h3+p,h4+p,details+*{margin-top:.8em}
article>h3,section>h4{margin-top:1.45em}article:target{border-color:#91a1ff}
html{scroll-padding-top:14px}h4{font-size:15px}article p,dd{white-space:pre-wrap}
nav.timeline{padding:0;gap:6px;border:0;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr))}
.timeline a{display:flex;flex-direction:column;text-decoration:none;border-radius:10px;padding:9px 12px;
background:#f4f6fd;font-size:15px;font-weight:600}.timeline a:hover,.timeline a:focus{background:#e7ecff}
.timeline small{font-weight:400;margin-left:33px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.turn{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;align-items:center;margin:0 0 18px}
.moment{border-top:1px solid #e2e6ef;padding-top:22px}.moment h3{font-size:20px;margin:0}
.moment .scene{border-left:3px solid #4152e2;background:#f3f6ff;padding:15px 18px;border-radius:0 12px 12px 0}
.scene p{color:#1f2847;line-height:1.9;margin:.4em 0 0}.moment summary,.scene small{font-weight:600;color:#384baf}
.moment details>h4{margin:18px 0 5px}.moment dl>div{display:grid;grid-template-columns:105px minmax(0,1fr);
padding:12px 10px;gap:14px;font-size:15px}.moment dl>div+div{border-top:1px solid #e9ecf5}
.moment dt{font-weight:500;color:#4b5873}.moment dd{color:#25324a}.added{background:#edf1ff}
.moment .added dt:after{content:"本步";font-size:12px;color:#3242ba;margin-left:7px}
@media screen and (max-width:610px){.moment dl>div{grid-template-columns:1fr;gap:4px}.timeline a{font-size:13px}
nav.timeline{grid-template-columns:repeat(2,minmax(0,1fr))}.timeline small{margin:0;font-size:12px}.turn{font-size:14px}}
@supports selector(:has(*)){@media screen{
.replay>.moment:not(:target){display:none}
.replay:not(:has(:target))>.moment:last-child{display:block}
}}
</style>
<body id="top"><main><small>图片知识库　/　离线存档</small><h1>创作记录</h1>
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


def instructions(call):
    """展示当时保存的岗位配置与使用情况。旧记录缺失的字段保持缺失。"""
    policy = call.get("policy") or {}
    if not policy:
        return ""

    def items(values):
        return escape("、".join(values)) if values else "无"

    tools = items(policy.get("tools"))
    if call["kind"] == "api97":
        request = call["request"]
        fields = request["fields"]
        return (
            "<p>97API　·　"
            + escape(fields["model"])
            + "　·　"
            + escape(fields["size"])
            + "　·　1 张</p><p>已省略服务密钥。按下列顺序提交附件。</p>"
        )
    if call["kind"] == "program":
        return f"<p>站内检索程序　{tools}</p>"
    rows = [f"可用工具　{tools}", f"外部 Skills　{items(policy.get('skills'))}"]
    if "tools" in call:
        rows.append(f"实际调用工具　{items(call['tools'])}")
    result = "<p><small>" + "　·　".join(rows) + "</small></p>"
    thread = (call.get("request") or {}).get("thread/start") or {}
    parts = []
    for key, title in (("baseInstructions", "通用约束"), ("developerInstructions", "岗位指令")):
        if thread.get(key):
            parts.append("<h4>" + title + "</h4>" + code(thread[key]))
    if parts:
        result += "<details><summary>执行时的提示词</summary>" + "".join(parts) + "</details>"
    return result


def article(num, call, files, *, step=None):
    name = f"{num:02d}　{call['title']}"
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
        f'<article id="r{num}"><small>{escape(stamp)}</small><h2>{escape(name)}</h2>',
        f'<a href="#s{step}">查看第 {step} 步的画面稿 →</a>' if step else "",
        "<h3>输入</h3>",
        instructions(call),
    ]
    if call["kind"] in ("codex", "api97"):
        for item, link in zip(call["images"], files["images"], strict=True):
            content.append(figure(link["path"], item))
        if call["kind"] == "api97":
            content.append(code(call["request"]["fields"]["prompt"]))
        else:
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


def frame_table(story, frame, changed):
    rows = []
    for group in story["groups"]:
        fields = []
        for key in group["fields"]:
            value = frame.get(key)
            if not value:
                continue
            mark = " class='added'" if key in changed else ""
            fields.append(
                f"<div{mark}><dt>{escape(story['fields'][key])}</dt><dd>{escape(value)}</dd></div>"
            )
        if fields:
            rows.extend([f"<h4>{escape(group['title'])}</h4><dl>", *fields, "</dl>"])
    return "".join(rows)


def progression(story, calls):
    """离线文件按实际记录回放。锚点可直接跳到每一步，不执行脚本，也不访问站点。"""
    if not story or not story["steps"]:
        return ""
    frame = story["initial"].copy()
    count = len(story["steps"])
    timeline, pages = [], []
    for i, step in enumerate(story["steps"], 1):
        role = story["plan"][i - 1]
        selected = step["selection"]
        agent = selected.get("agent") or {}
        title = agent.get("name", "不启用")
        label = f"{i:02d}　{escape(role['title'])}"
        timeline.append(f'<a href="#s{i}">{label}<small>{escape(title)}</small></a>')
        indexes = [n for n, call in enumerate(calls, 1) if call["role"] == role["role"]]
        controls = [f'<a href="#r{n}">执行记录 {n}</a>' for n in indexes]
        if i > 1:
            controls.insert(0, f'<a href="#s{i - 1}">← 上一步</a>')
        if i < count:
            controls.append(f'<a href="#s{i + 1}">下一步 →</a>')
        changes = {c["field"]: c["after"] for c in step["changes"]}
        old = frame.get("picture")
        frame.update(changes)
        scene = frame.get("picture") or frame.get("message") or frame.get("subject") or frame["topic"]
        changed = "、".join(story["fields"][key] for key in changes) or "画面内容不变"
        body = [
            f'<section class="moment" id="s{i}"><div class="turn">{"".join(controls)}</div>',
            f"<h3>{label} · {escape(title)}</h3><p>{escape(role['question'])}</p>",
            f'<div class="scene"><small>本步更新　{escape(changed)}</small><p>{escape(scene)}</p></div>',
        ]
        if old and "picture" in changes:
            body.append(f"<details><summary>对照上一步画面</summary><p>{escape(old)}</p></details>")
        if step["decision"] and step["decision"] not in (scene, "不启用"):
            body.append(f"<h4>本步决定</h4><p>{escape(step['decision'])}</p>")
        tag = "不启用原因" if step["status"] == "skip" else "选择依据"
        body.append(f"<h4>{tag}</h4><p>{escape(selected['why'])}</p>")
        if step["why"] and step["why"] != selected["why"]:
            body.append(f"<p>{escape(step['why'])}</p>")
        if selected.get("options"):
            body.append("<details><summary>本岗可用的做法</summary><ul>")
            for option in selected["options"]:
                chosen = " · 已选" if option["id"] == agent.get("id") else ""
                when = option.get("when", "")
                body.append(f"<li><b>{escape(option['name'])}{chosen}</b>　{escape(when)}</li>")
            body.append("</ul></details>")
        body.extend(
            [
                "<details open><summary>此时的完整画面稿</summary>",
                frame_table(story, frame, changes),
                '</details><footer><a href="#story">返回步骤目录 ↑</a></footer></section>',
            ]
        )
        pages.extend(body)
    return (
        '<article id="story"><h2>画面演变</h2>'
        f"<p>{escape(story['initial']['topic'])}</p>"
        '<nav class="timeline" aria-label="已完成步骤">' + "".join(timeline) + "</nav>"
        '<div class="replay">' + "".join(pages) + "</div></article>"
    )


def archive(records, read):
    """read 只接收服务端查询到的条目。核对实际字节后才加入包，避免导出错图或占位文件。"""
    out = SpooledTemporaryFile(max_size=8 * 1024**2)
    written = set()
    links, contents, mapping = [], [], []
    story = records.get("story")
    steps = {s["role"]: i for i, s in enumerate((story or {}).get("steps", ()), 1)}

    try:
        with zipfile.ZipFile(out, "w") as z:

            def attach(call, info, position):
                ext = recording.IMAGE_EXTENSIONS[info["mimeType"]]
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
                link, content = article(number, call, files, step=steps.get(call["role"]))
                links.append(link)
                contents.append(content)
            page = (
                HEAD
                + progression(story, records["calls"])
                + '<h2 id="calls">按执行顺序查看</h2><nav aria-labelledby="calls">'
                + "".join(links)
                + "</nav>"
                + "".join(contents)
                + "</main></body></html>"
            )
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
