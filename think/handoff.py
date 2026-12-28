"""给人和 97API 共用的生图输入。预览、归档、下载和发送都使用同一份结构。"""

import json
import zipfile
from functools import lru_cache
from io import BytesIO

import finishing
import image_api
import recording
from catalog import image_files
from storage import Busy

USES = {
    "layout": ("构图参考", "只借鉴空间、比例与留白；不复制主体、标记或原文案。"),
    "palette": ("配色参考", "只借鉴色彩关系与明暗层次；不改变主体本色、文字与标记。"),
    "texture": ("质感参考", "只借鉴笔触、表面质感与光影表现；不复制图案或标记。"),
}


@lru_cache(maxsize=4)
def _reference(file, revision):
    # 只缓存共享图库的格式转换。客户图和已保存的底图从各自的私有区取。
    return image_files(file.read_bytes())[0]


def reference(library, key, expected=None):
    file = library.file(key, False)
    stat = file.stat()
    data = _reference(file, (stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size))
    if expected is not None and expected != recording.digest(data):
        raise Busy("参考图已经变化，请重新核对。")
    return data


def selected(choices, options, load):
    """仅对用户逐张指定、且属于该方案的图库图做格式转换。检索候选默认不随图发送。"""
    if not isinstance(choices, list) or len(choices) > 2:
        raise ValueError("最多选择两张图库参考")
    available = {row["id"]: row for row in options}
    refs = []
    seen = set()
    for option in choices:
        if (
            not isinstance(option, dict)
            or not isinstance(option.get("id"), str)
            or not isinstance(option.get("use"), str)
            or option["use"] not in USES
            or option["id"] not in available
            or option["id"] in seen
        ):
            raise ValueError("请为本方案中的每张图库参考选择一种用途")
        key = option["id"]
        seen.add(key)
        label, use = USES[option["use"]]
        refs.append({"kind": "guide", "key": key, "label": label, "use": use, "mode": option["use"]})
    images = [load(available[ref["key"]]) for ref in refs]
    return refs, images


def sections(spec, refs):
    draft = spec.get("sheet")
    rows = [
        finishing.block(
            "goal",
            "制图任务",
            "按以下要求制作一张完整的设计成图。画面铺满画布，不做拼贴提案、样机展示或带界面的预览。",
        )
    ]
    if refs:
        lines = [f"图 {i} · {ref['label']}　{ref['use']}" for i, ref in enumerate(refs, 1)]
        if spec["products"]:
            lines.append(
                "以实物或素材照为准保留外观、比例、可见商标和图案位置。未指定时不照搬原片背景。"
            )
        if any(ref["kind"] == "guide" for ref in refs):
            lines.append("图库图仅供指定用途参考，优先保留用户素材中的主体和下文指定的文字。")
        rows.append(finishing.block("images", "参考图与用途", "\n".join(lines)))
    if draft:
        rows.extend(draft["sections"])
    else:
        rows.append(finishing.block("manuscript", "画面与文字", spec["instructions"]))
        if spec["ratio"]:
            rows.append(finishing.block("ratio", "画幅", spec["ratio"]))
        rows.append(
            finishing.block(
                "limits",
                "文字与真实性约束",
                "忠实排印指定文案，标点和汉字准确，保留安全边距。未核实资料、比例及核对提示不得上图。不要生成二维码。",
            )
        )
    if spec["note"]:
        rows.append(finishing.block("note", "本次画面调整，不印在图上", spec["note"]))
    return rows


def compose(spec, refs, files):
    rows = sections(spec, refs)
    text = finishing.render({"sections": rows})
    ratio = spec["ratio"] or "1:1"
    request = image_api.request_fields(text, ratio, len(refs))
    images = []
    for index, (ref, photo, entry) in enumerate(zip(refs, files, request["files"], strict=True), 1):
        meta = recording.describe(photo)
        if meta["mimeType"] != entry["mimeType"]:
            raise Busy("附件格式已变化，请重新选择素材。")
        images.append({"index": index, "file": entry["file"], **ref, **meta})
    return {
        "version": 2,
        "kind": "api97",
        "policy": image_api.policy(),
        "request": request,
        "images": images,
        "digest": recording.fingerprint(request, images),
        "methods": [],
        "mapping": {},
        "sections": rows,
        "ratio": ratio,
    }


def prompt(packet):
    if packet.get("kind") == "api97":
        return packet["request"]["fields"]["prompt"]
    # 早期成图按当时的真实请求回看下载，不能改写成 97API 的记录。
    return packet["request"]["turn/start"]["input"][0]["text"]


def ensure(packet, files, expected=None):
    if expected is not None and expected != packet["digest"]:
        raise Busy("生图输入已经变化。请重新核对提示词和参考图。")
    if [recording.digest(data) for data in files] != [
        i["sha256"] for i in packet["images"]
    ] or recording.fingerprint(packet["request"], packet["images"]) != packet["digest"]:
        raise Busy("附件与记录不一致，请检查素材后重试。")


def archive(packet, files):
    ensure(packet, files)
    # 下载不含素材库键、项目号、会话号或本机路径。相对路径可直接用于逐图加载。
    manifest = {k: packet[k] for k in ("version", "digest", "request", "policy", "ratio", "sections")}
    if packet.get("kind") == "api97":
        manifest["kind"] = "api97"
    manifest["images"] = [{k: v for k, v in r.items() if k != "key"} for r in packet["images"]]
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("prompt.txt", prompt(packet))
        z.writestr("request.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for item, data in zip(packet["images"], files, strict=True):
            z.writestr(item["file"], data)
    return out.getvalue()
