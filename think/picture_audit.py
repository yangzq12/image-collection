"""核对其他会话的两组图片比较。读取已生成的图和票，不触发外部调用。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0,str(Path(__file__).parent))
from build import ROOT, read, require, write

SOURCES = ROOT/"docs/think-research/images"
OUT = ROOT/"docs/image-study"
PHOTOS = ROOT/"web/study-assets"
STUDY = OUT/"votes.json"
RESULT = OUT/"scores.json"
FIRST = [f"F{i:02}" for i in range(2,40,4)]
SECOND = [f"p{i:02}" for i in range(1,21)]
NAMES = ("opus","sonnet","haiku")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_file(path):
    """原件有重新压缩和大小变化。按归一坐标读 RGB 样点，仅作一一对应检查。"""
    from PIL import Image
    with Image.open(path) as im:
        require(im.format == "JPEG" and im.mode == "RGB", "需 RGB JPEG 图片")
        w,h = im.size
        return [v for y in range(35) for x in range(31)
                for v in im.getpixel((int((x+.51)*w/31),int((y+.51)*h/35)))]


def align(blind, targets, key):
    image = inspect_file(blind)
    differences = sorted((round(sum(abs(a-b) for a,b in zip(image,reference,strict=True))/len(image),4),name)
                         for name,reference in targets.items())
    distance, nearest = differences[0]
    runner = differences[1][0]
    require(nearest == key and distance < runner, "同组图片不匹配 "+key)
    return {"nearest": distance, "second": runner, "hash": digest(blind)}


def originals():
    """仅使用已经提交的文字档案交叉核对图片归属，不改分、不读写作缓存。"""
    return {v["qid"]:v for v in map(json.loads,(ROOT/"docs/evaluation/official.jsonl").read_text().splitlines())
            if v["qid"] in FIRST}


def compile_sources():
    folder=SOURCES
    paths={}
    def add(code, file, raw, target):
        require(code not in paths, "图号重复")
        paths[code] = file
        return align(file,raw,target)

    # 按提交的字母核对首轮，匿名图与完整原图编码不同。
    measures = read(folder/"judges.json")
    key=read(folder/"key.json")
    topics=read(folder/"topics.json")
    scores={j:{} for j in NAMES}
    for j in NAMES:
        for v in measures[j].split(";"):
            q,words=v.split(":")
            scores[j][q]=dict(x.split("=") for x in words.split(","))
    comparisons=[]
    for q in FIRST:
        data=key[q]
        raw={name:inspect_file(folder/("raw/"+name+".jpg")) for name in data.values()}
        rows={}
        for letter in topics[q]["letters"]:
            name=data[letter]
            source=name.split("-")[-1]
            rows[letter]={"source":source, **add(q+"-"+letter,folder/"blind"/(q+"-"+letter+".jpg"),raw,name)}
        comparisons.append({"qid":q,"topic":topics[q]["brief"],"rows":rows,
                            "votes":{j:scores[j][q] for j in NAMES}})
    folder=SOURCES/"repair"
    key=read(folder/"key.json")
    reviews=read(folder/"judges.json")["raw"]
    topics=read(folder/"topics.json")
    marks=dict(v.split("=") for v in reviews["reads"].split())
    pairs={j:dict(row.split(":") for row in reviews["pairs"][j].split()) for j in NAMES}
    changes=[]
    for entry in key["pairs"]:
        q=entry["code"]
        slots=key["sheet"][q]
        require(entry["need"]==topics[q],"题目不一致")
        raw={name:inspect_file(folder/("raw/"+name+".jpg")) for name in slots.values()}
        rows={}
        for letter, name in slots.items():
            role=name[-1]
            require(name==f'R{entry["id"]}-{entry["post"]}-{role}',"修订编号有误 "+q)
            # 两位盲读者拿到的 A、B 顺序，可能与并排比较图的顺序相反。
            origin=next(l for l in "AB" if key["cold"][l+"-"+q]==name)
            file=folder/"cold"/origin/(q+".jpg")
            rows[letter]={"source":role, "blind":origin, "reads":[marks[origin+j+"-"+q] for j in "12"],
                          **entry[role], **add(q+"-"+letter,file,raw,name)}
        changes.append({"qid":q,"topic":topics[q],"post":entry["post"],"rows":rows,
                        "votes":{j:pairs[j][q].split("/") for j in NAMES}})
    accounting={}
    calls=[json.loads(l) for l in (SOURCES/"calls.jsonl").read_text().splitlines()]
    for group in ("F","R"):
        log=[v for v in calls if v["step"].startswith(group)]
        accounting[group]={"responses":len(log),"ok":sum(bool(v["ok"]) for v in log),
                           "uncertain":sum(bool(v.get("uncertain")) for v in log),
                           "yuan":round(sum(v.get("yuan",0) for v in log),4)}
    return {"comparison":comparisons, "revision":changes, "ledger":accounting},paths


def check(data, media=True):
    first,second=data["comparison"], data["revision"]
    require([r["qid"] for r in first]==FIRST and [r["qid"] for r in second]==SECOND, "需要两组固定题目")
    original=originals()
    stats={"steady":0,"fresh":0,"steady_topics":0,"fresh_topics":0,"same":0,"system_text":0}
    hard={"S":set(),"G":set()}
    flagged=Counter()
    all_images={}
    for entry in first+second:
        q=entry["qid"]
        require(set(entry["votes"])==set(NAMES),"评委表不全")
        for letter,item in entry["rows"].items():
            require(re.fullmatch("[A-F]",letter) and item["nearest"]<item["second"], "映射不明确")
            file=q+"-"+letter+".jpg"
            require(file not in all_images,"图号重复")
            all_images[file]=item["hash"]
            if media:
                path=PHOTOS/file
                require(path.is_file() and not path.is_symlink() and digest(path)==item["hash"], "图片有变化 "+file)
    require(len(all_images)==len(set(all_images.values()))==98, "匿名图数量或去重有变化")
    for r in first:
        q=r["qid"]
        text=original[q]
        stats["system_text"]+=int(text["comparisons"]["general"]["winner"]==0)
        require(r["topic"]==text["brief"],"原题有变化 "+q)
        src={a:v["source"] for a,v in r["rows"].items()}
        expected={label+str(i+1) for label,arm in (("S","system"),("G","general"))
                  for i,_ in enumerate(text["arms"][arm]["ideas"])}
        require(len(src)==len(expected) and set(src.values())==expected,"稿件不匹配 "+q)
        counts=Counter()
        for v in r["votes"].values():
            require(set(v)==set("abux") and v["a"] in src and v["b"] in src and set(v["u"]+v["x"])<=src.keys(),
                    "选项有误 "+q)
            for field,k in (("steady","a"),("fresh","b")):
                counts[field]+=src[v[k]].startswith("S")
            stats["same"]+=v["a"]==v["b"]
            for letter in v["u"]:
                which=src[letter][0]
                flagged[which]+=1
                hard[which].add(q+letter)
        for metric in counts:
            stats[metric]+=counts[metric]
            stats[metric+"_topics"]+=counts[metric]>=2
    stats.update(mentions=dict(flagged),distinct={k:len(v) for k,v in hard.items()})
    trials={"o":Counter(),"r":Counter()}
    groups=Counter()
    for r in second:
        rows=r["rows"]
        require(set(rows)==set("AB") and {v["source"] for v in rows.values()}=={"o","r"} and
                {v["blind"] for v in rows.values()}==set("AB"),"修订图未成对")
        groups[r["post"]]+=1
        for letter,v in rows.items():
            reads=v["reads"]
            require(len(reads)==2 and all(re.fullmatch("[012]!?",a) for a in reads),"盲读分数有误")
            num=sum(a[0]=="2" for a in reads)
            scores=trials[v["source"]]
            scores.update({"right":num,"both":int(num==2),"none":int(num==0)})
            for a,b,flag in r["votes"].values():
                require(a in ("A","B","平") and b in ("A","B","平") and flag in ("A","B","AB","-"),
                        "比较结果有误")
                scores["clear"]+=a==letter
                scores["fresh"]+=b==letter
                scores["errors"]+=letter in flag
    return {"images":len(all_images), "comparison":stats,"revision":{k:dict(v) for k,v in trials.items()},
            "by_post":dict(groups),"ledger":data["ledger"]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("collect","check","compare","scores"))
    args=parser.parse_args()
    if args.action=="collect":
        require(not STUDY.exists() and not PHOTOS.exists(),"保留已归档数据，不得覆盖")
        data,paths=compile_sources()
        scores=check(data,False)
        PHOTOS.mkdir()
        for key,file in paths.items():
            shutil.copyfile(file,PHOTOS/(key+".jpg"))
        write(STUDY,data)
        write(RESULT,scores)
    data=read(STUDY)
    if args.action=="compare":
        rebuilt,_=compile_sources()
        require(data==rebuilt,"来源记录已经变动")
    scores=check(data,media=args.action!="scores")
    require(read(RESULT)==scores,"读图或计票结果有误")
    if args.action=="scores":
        print("仅复核票据与稿件映射，未核验本机配图。")
    print(json.dumps(scores,ensure_ascii=False))


if __name__=="__main__":
    main()
