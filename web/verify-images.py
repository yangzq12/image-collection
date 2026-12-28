"""对运行中的同机网页只发 GET。核查登录、七份示范原图、两组研究及六题首投前可见内容。"""
from argparse import ArgumentParser
from base64 import b64encode
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets


ROOT = Path(__file__).resolve().parents[1]


def ensure(condition,name):
    if not condition:
        raise RuntimeError("页面资料不符合预期　"+name)


def read(name):
    return json.loads((ROOT/name).read_text())


def verify(port):
    viewer=secrets.token_hex(16)
    login=b64encode(("gallery:"+(ROOT/"data/password.txt").read_text().strip()).encode()).decode("ascii")
    def request(path, anonymous=False):
        session=HTTPConnection("127.0.0.1",port,timeout=7)
        headers={"X-Study":viewer}
        if not anonymous:
            headers["Authorization"]="Basic "+login
        try:
            session.request("GET",path,headers=headers)
            r=session.getresponse()
            ensure(r.status==(401 if anonymous else 200),path+" "+str(r.status))
            return r.read()
        finally:
            session.close()
    def data(key):
        return json.loads(request("/api/think/"+key))
    def digest(path):
        return hashlib.sha256(request(path)).hexdigest()

    protected=["/think","/api/think/health","/api/think/net","/api/think/study","/think/app.js","/library",
               "/think/examples/breakfast.png","/api/think/picture-study","/api/think/picture-study/p01",
               "/think/compare/F02-A.jpg","/api/think/trial-kit","/api/think/trial-recent"]
    for path in protected:
        request(path,True)
    health=data("health")
    original=data("net")
    kit=data("trial-kit")
    ensure(health["items"]==len(original["items"])==90 and health["trial"]["items"]==96 and
           len(kit["extra"])==6 and len(kit["examples"])==2,"版本或数量")
    examples=read("web/examples/return.json")["art"]+read("web/examples/umbrella-art.json")+read("web/examples/trial-art.json")
    expected={r["path"]:r["sha256"] for r in examples}
    served={}
    for r in data("examples")+kit["examples"]:
        art=r.get("art",[])
        for entry in art.values() if isinstance(art,dict) else art:
            for img in entry if isinstance(entry,list) else [entry]:
                served[img["path"]]=img["sha256"]
    ensure(expected==served and len(served)==7,"示意图索引")
    for name,value in expected.items():
        ensure(digest(name)==value,"示意图原件")
    study=read("docs/image-study/votes.json")
    cases={v["qid"]:v for v in study["comparison"]+study["revision"]}
    ready=data("picture-study")
    ensure(ready["scores"]==read("docs/image-study/scores.json"),"图片分数")
    ensure([v["id"] for v in ready["topics"]]==list(cases),"成图题号")
    seen=set()
    for test in ready["topics"]:
        code=test["id"]
        source=cases[code]
        ensure(set(test)=={"id","letters","topic"} and bool(test["topic"])==code.startswith("F"),"揭晓前字段")
        reveal=data("picture-study/"+code)
        ensure(reveal["topic"]==source["topic"] and set(reveal["letters"])==set(source["rows"]),"揭晓字段")
        for key,row in source["rows"].items():
            name="/think/compare/"+code+"-"+key+".jpg"
            ensure(digest(name)==row["hash"],name)
            seen.add(name)
    ensure(len(seen)==98,"图片数量")
    published=read("data/think/showcase/manifest.json")
    blind={v["id"]:{p["sha256"] for p in v["entries"]} for v in published}
    rows=data("study")["rows"]
    ensure(len(rows)==len(blind)==6,"盲选数量")
    for r in rows:
        ensure(set(r)<={"id","topic","ratio","notice"},"盲选揭晓前字段")
        pair={digest("/think/trial/"+r["id"]+"/"+letter) for letter in "ab"}
        ensure(len(pair)==2 and pair==blind[r["id"]],"盲选原图")
    print(f"只读核对通过。{len(protected)} 个入口需登录，原版 90 条、试用版 96 条，示范图 7 张、研究图 98 张、六题盲选图 12 张。")


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=3395)
    args=parser.parse_args()
    verify(args.port)
