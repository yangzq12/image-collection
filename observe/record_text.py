"""只在本机观察详情和历史还原工具中拼回还原提示词。检索和写作只读文字知识。"""
import json


def with_prompts(path):
    records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    private = path.with_name("restore-prompts.json")
    if path.name == "library.json" and private.is_file() and not private.is_symlink():
        for key, prompt in json.loads(private.read_text(encoding="utf-8")).items():
            if key in records and isinstance(prompt, str):
                records[key]["restore_prompt"] = prompt
    return records
