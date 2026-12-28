"""同题再问一次的手填示范。用真实岗位、候选和空白历史重放两轮，不请求模型。"""
import argparse
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from build import read, require, write
from flow import Flow
from net import Net
from runtime import Runtime

FOLDER = Path(__file__).resolve().parents[1] / "web/examples"
STEPS = FOLDER / "umbrella-steps.json"
SAVED = FOLDER / "umbrella.json"


def replay(inputs):
    topic = inputs["topic"]
    rows = []
    with closing(Runtime(Flow(Net.isolated(), keep=False))) as rt:
        for index, answers in enumerate(inputs["rounds"]):
            step = rt.guide(topic, 3, str(index+1)*32)
            previous = []
            for stage, value in zip(("审题", "创意", "元素", "表现"), [{"read": inputs["read"]}]+answers, strict=True):
                require(step["stage"] == stage, "步骤顺序错误")
                if stage == "创意":
                    previous = step["fields"]["previous"]
                step = rt.sheet(step["session"], stage=stage, answers=value)
                require(not step.get("errors"), str(step.get("errors", [])))
            require(step["done"] and not step["dropped"] and len(step["ideas"]) == 3, "这份示范需完整交回三条")
            require(step["preflight"]["previous"] == previous, "旧稿范围有变化")
            ideas = [{k: v for k, v in idea.items() if k != "编号"} for idea in step["ideas"]]
            rows.append({"topic": topic, "read": step["read"], "ideas": ideas, "dropped": [],
                         "previous": previous, "label": ("修伞 · 首问", "修伞 · 复问")[index],
                         "source": "同题两轮 · 分步手写"})
        require(len(rows) == 2 and not rows[0]["previous"], "需要从空白历史按顺序重放两轮")
        require(rows[1]["previous"] == [v["创意"]["画面"] for v in rows[0]["ideas"]], "前一轮未交给下一轮")
        require(rt.store.first("SELECT count(*) FROM jobs")[0] == 0, "出现非预期自动任务")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "build"))
    opts = parser.parse_args()
    examples = replay(read(STEPS))
    if opts.action == "build":
        write(SAVED, examples)
    require(read(SAVED) == examples, "与已展示的两轮结果不同")
    for row in examples:
        print(row["label"], "旧稿数", len(row["previous"]), "实际选用",
              [p["创意"]["知识编号"] for p in row["ideas"]])


if __name__ == "__main__":
    main()
