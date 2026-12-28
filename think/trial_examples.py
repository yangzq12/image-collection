"""重放试用版的文字接入样例与手写说明图，不需要渠道或已保存的请求。"""
import argparse
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from build import DATA, read, require, write
from storage import pack
from trial import TrialRuntime

DIR = DATA.parents[1]/"web/examples"
DEMO = DIR/"trial.json"
SOURCE = DIR/"breakfast-steps.json"
INFO = DIR/"info-steps.json"


def replay(data, number):
    stages = iter(data["steps"])
    seen = []
    def writer(tasks):
        step = next(stages, None)
        require(step and step["stage"] == tasks[0]["stage"], "任务步骤有变化")
        if step["stage"] == "盲读":
            for t in tasks:
                require(data["topic"] not in t["input"], "读者不应收到原始委托")
        seen.append(step["stage"])
        return step["answers"]
    with closing(TrialRuntime(writer=writer)) as rt:
        job = rt.start(data["topic"], number, wait=True)
        require(job["state"] == "done", "重放未完成 "+job["error"])
        value = job["result"]
        require(next(stages,None) is None, "还有未使用的步骤")
        require(not rt.store.file and not value["ratings"], "示范需要空白记忆")
        for idea in value["ideas"]:
            idea.pop("编号")
        result = {k:value[k] for k in ("topic","ideas","read","trial","preflight","dropped","trail")}
        result["sequence"] = seen
        require(value["session"] not in pack(result), "不能保留演示会话编号")
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("collect","build","check"))
    args=parser.parse_args()
    if args.action == "collect":
        require(not SOURCE.exists(),"示例底稿已存在")
        incoming=read(DATA/"dev/trial-check.json")
        require(set(incoming)=={"topic","steps"} and all(set(t)=={"stage","answers"} for t in incoming["steps"]),
                "只保留审题与逐步答案")
        replay(incoming,3)
        write(SOURCE,incoming)
    results = [replay(read(SOURCE),3)]
    if INFO.is_file():
        results.append(replay(read(INFO),2))
    if args.action != "check":
        write(DEMO,results)
    require(results==read(DEMO),"展示内容与逐步重放不符")
    for r in results:
        print(r["read"]["subject"], "交付",len(r["ideas"]), "弃稿",len(r["dropped"]), " → ".join(r["sequence"]))


if __name__=="__main__":
    main()
