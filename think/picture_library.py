"""已登录的图片对照页。初始列表不含来源信息，个人选择只留在浏览器。"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"docs/image-study"
MEDIA=ROOT/"web/study-assets"
PHOTO=re.compile(r"(?:F[0-9]{2}-[A-F]|p[0-9]{2}-[AB])\.jpg")


@lru_cache(maxsize=1)
def material():
    path=SOURCE/"votes.json"
    if not path.is_file():
        return {},{}
    data=json.loads(path.read_text())
    rows={v["qid"]:v for family in ("comparison","revision") for v in data[family]}
    return rows,json.loads((SOURCE/"scores.json").read_text())


def available():
    if not MEDIA.is_dir() or MEDIA.is_symlink():
        return False
    rows,_=material()
    files=[MEDIA/(q+"-"+letter+".jpg") for q,r in rows.items() for letter in r["rows"]]
    return len(files)==98 and all(p.is_file() and not p.is_symlink() for p in files)


def manifest():
    rows,scores=material()
    misses=[q for q,r in rows.items() if q.startswith("p") and any(
        v["source"]=="r" and all(not t.startswith("2") for t in v["reads"]) for v in r["rows"].values())]
    return {"misses":misses,"topics":[{"id":q,"letters":list(r["rows"]), "topic":r["topic"] if q.startswith("F") else ""}
                      for q,r in rows.items()], "scores":scores}


@lru_cache(maxsize=1)
def texts():
    with (ROOT/"docs/evaluation/official.jsonl").open(encoding="utf-8") as stream:
        return {v["qid"]:v for v in map(json.loads,stream) if v["qid"] in material()[0]}


def reveal(code):
    rows,_=material()
    if code not in rows:
        return None
    doc=rows[code]
    result={}
    for letter,row in doc["rows"].items():
        key=row["source"]
        if code.startswith("F"):
            who="system" if key.startswith("S") else "general"
            rec=texts()[code]["arms"][who]["ideas"][int(key[1])-1]
            if who=="system":
                c=rec["创意"]
                entry={"label":"知识库 · "+c["岗位"].split(" ",1)[-1],"picture":c["画面"],"line":c["主要的一句字"]}
            else:
                entry={"label":"通用写手","picture":rec["picture"],"line":rec["line"]}
            entry.update(steady=sum(v["a"]==letter for v in doc["votes"].values()),
                         fresh=sum(v["b"]==letter for v in doc["votes"].values()),
                         unclear=sum(letter in v["u"] for v in doc["votes"].values()),
                         errors=sum(letter in v["x"] for v in doc["votes"].values()))
        else:
            entry={"label":"修改前" if key=="o" else "修改后",
                   "picture":row["picture"],"line":row["line"],
                   "correct":sum(t.startswith("2") for t in row["reads"]),
                   "steady":sum(v[0]==letter for v in doc["votes"].values()),
                   "fresh":sum(v[1]==letter for v in doc["votes"].values()),
                   "errors":sum(letter in v[2] for v in doc["votes"].values())}
        result[letter]=entry
    return {"topic":doc["topic"],"letters":result,"post":doc.get("post","")}


def photo(name):
    if not PHOTO.fullmatch(name):
        return None
    q,letter=name[:-4].split("-")
    row=material()[0].get(q,{}).get("rows",{}).get(letter)
    path=MEDIA/name
    if not row or not path.is_file() or path.is_symlink() or MEDIA.is_symlink():
        return None
    body=path.read_bytes()
    return body if hashlib.sha256(body).hexdigest()==row["hash"] else None
