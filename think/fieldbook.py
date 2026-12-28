"""把已审核的七幅演示稿和两版方法编成独立、无外链的图文手册。"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT/"web"
SAMPLES = WEB/"examples"
DATA = ROOT/"data/think"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def must(value):
    if not value:
        raise ValueError("手册所需的图稿或知识有变动，请先核对样例")


def methods():
    posts={v["id"]:v for v in read(DATA/"posts.json")}
    original=read(DATA/"items.json")
    extra=read(DATA/"learn/info/catalog.json")["items"]
    must((len(original),len(extra),len(posts))==(90,6,16))
    result=[]
    for row in original+extra:
        post=posts[row["post"]]
        result.append({k:row.get(k,"") for k in ("id","name","why","check","how","when","not_when")} |
                      {"post":post["name"], "layer":post["layer"],"trial":row in extra,
                       "examples":[{"say":v["say"],"see":v["see"]} for v in row["examples"][:2]]})
    must(len(set(v["id"] for v in result))==96)
    return result


def picture(v,title,idea,prior=False):
    filename=v["path"].split("/")[-1]
    must(re.fullmatch("[a-z-]+[.]png",filename) and v["path"]=="/think/examples/"+filename)
    path=SAMPLES/filename
    if not path.is_file():
        raise ValueError("图文手册需要本机示范图，请先按 docs/collection.md 恢复 web 媒体包")
    must(path.is_file() and not path.is_symlink())
    raw=path.read_bytes()
    must(hashlib.sha256(raw).hexdigest()==v["sha256"] and raw.startswith(b"\x89PNG"))
    ids=[] if prior else [s["知识编号"] for s in
                          (idea["创意"],*idea["元素"].values(),*idea["表现"].values()) if s["知识编号"]]
    return {"title":title,"image":base64.b64encode(raw).decode("ascii"),"file":filename,
            "prompt":v["prompt"],"review":v["review"],"alt":v["alt"],"ids":ids}


def cases():
    breakfast,exchange=read(SAMPLES/"trial.json")
    revision,final,route=read(SAMPLES/"trial-art.json")
    first,second=read(SAMPLES/"umbrella.json")
    whale,catch=read(SAMPLES/"umbrella-art.json")
    books=read(SAMPLES/"return.json")
    letters,station=books["art"]
    must(whale["round"]==0 and catch["round"]==1 and not revision["revision"] and final["revision"])
    must(revision["index"]==final["index"]==2 and route["index"]==1)
    return [
        {"name":"取早餐","topic":breakfast["topic"],"kicker":"独立盲读与修改","title":"谁在窗边取早餐？",
         "copy":"第一位读者看出了预订和取餐，漏掉了上班路过。保留箭头窗台，补入工牌、电脑包和前方的写字楼。再读时，读者说出了上班途中不用进店。",
         "note":"8.6 版文字接口样例。两次读者只收到文字。两幅图分别在事后根据该轮描述制作。",
         "art":[picture(revision,"初稿 · 窗口与手",None,True),picture(final,"修改稿 · 赶路的人",breakfast["ideas"][2])]},
        {"name":"修雨伞","topic":first["topic"],"kicker":"同一题的两次写作","title":"旧伞为什么值得留下？",
         "copy":"两次都从人心出发。首轮看旧物上的私人记号，第二轮回到将要扔伞的瞬间。可以遮住标题，只比较两幅画面的动作。",
         "note":"手写分步示范。两轮共交六稿，各取人心岗位一稿制图，两个做法分别是 C52、C34。",
         "art":[picture(whale,"首问 · 伞沿的小鲸鱼",first["ideas"][whale["index"]]),
                picture(catch,"复问 · 钩住招牌的伞柄",second["ideas"][catch["index"]])]},
        {"name":"还图书","topic":books["topic"],"kicker":"同一题的两种来路","title":"闭馆以后，书还往哪儿还？",
         "copy":"一路用“还”字的字形做投书口，另一路把还书放回下班人手里。先看观众会认出什么，再检查地点、动作和时间条件是否齐全。",
         "note":"手写分步示范。两稿分别从视觉形象和人心出发。地点、标识与设备仅作示意。",
         "art":[picture(letters,"视觉形象 · 字形与投书口",books["ideas"][0]),
                picture(station,"人心 · 赶时间的乘客",books["ideas"][1])]},
        {"name":"换书日","topic":exchange["topic"],"kicker":"直接说明操作步骤","title":"把三件事按顺序说清楚",
         "copy":"让图形标注负责每段指向，再由版式安排视线。两次出现的同一本书把挑选和亮出封面的动作连在一起。对照右侧箭头，看它是否落到预定的对象上。",
         "note":"第六版手写说明图示范。这里直接跳过创意岗位。E5 设计图形标注，P1 安排构图版式。",
         "art":[picture(route,"流程线 · 交卡、挑书、亮出封面",exchange["ideas"][1])]},
    ]


def build():
    projects=cases()
    catalog=methods()
    pictures=[v for r in projects for v in r["art"]]
    must(len(set(v["file"] for v in pictures))==len(pictures)==7)
    must(set(i for v in pictures for i in v["ids"])<={v["id"] for v in catalog})
    # 文件完全由库内的固定知识与审核过的示范稿构成，排除账号、原图库、票据和历史。
    body=json.dumps({"cases":projects,"methods":catalog},ensure_ascii=False,separators=(",",":"))
    body=body.replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")
    html=(WEB/"fieldbook.html").read_text()
    for mark,value in (("@@CSS@@",(WEB/"fieldbook.css").read_text()),
                       ("@@JS@@",(WEB/"fieldbook.js").read_text()), ("@@DATA@@",body)):
        must(html.count(mark)==1)
        html=html.replace(mark,value)
    return html


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    try:
        content=build()
    except ValueError as err:
        parser.error(str(err))
    with args.out.open("x",encoding="utf-8") as f:
        f.write(content)
    print(args.out.name,len(content.encode("utf-8")),"bytes")


if __name__=="__main__":
    main()
