"""把当前的知识库放到查看网页上：缩略图、当前用哪两份文件、有没有用的对比。
python observe/show.py
python observe/show.py <轮次> <对照文件:给法> <知识库文件:给法> <说明>　　再更新「有没有用」的对比，票数从 data/observe/judge/<轮次> 里读"""
import json, random, re, sys; from concurrent.futures import ThreadPoolExecutor; from pathlib import Path; from PIL import Image, ImageOps
ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / 'data/observe'

def thumb(pid):
    source, key = pid.split('/'); to = OUT / 'thumbs' / source / (key + '.jpg')
    if to.exists(): return 0
    file = next((ROOT / 'library' / source / key[:2]).glob(key + '.*'), None)
    if not file: return 0
    to.parent.mkdir(parents=True, exist_ok=True); im = ImageOps.exif_transpose(Image.open(file)).convert('RGB'); im.thumbnail((420, 420)); im.save(to, quality=80); return 1

def named(r):
    """选中的画面用了哪个办法。模型有时只写「参考3」，换成办法的名字。"""
    s = r['ideas'][int(r['pick']) - 1]['source']; n = re.match(r'(?:参考)?\s*(\d+)', s); ways = r.get('ways') or []
    return ways[int(n[1]) - 1] if n and int(n[1]) <= len(ways) else '没有套用现成的办法'

def pairs(name, a, b, note):
    """谁胜看独立智能体的票（x-1、y-2 这类）；没有的话，用接口模型的（x-gpt、y-gpt）。"""
    sys.path.append(str(Path(__file__).parent / 'test')); from pairs import load
    A, B = load(a), load(b); key = json.loads((OUT / 'judge-keys' / f'{name}.json').read_text()); votes = lambda like: {f.stem: json.loads(f.read_text()) for f in sorted((OUT / 'judge' / name).glob(like))}; J = votes('[xy]-[0-9].json') or votes('[xy]-*.json'); rows = []
    for i, k in key.items():
        v = [k[w[0]][0 if j[i]['pick'] == '左' else 1] for w, j in J.items() if i in j]; n = v.count('b'); r = B[i.lstrip('0') or '0'] if (i.lstrip('0') or '0') in B else B[int(i)]
        rows.append({'need': r['need'], 'with': Path(r['file']).stem, 'without': Path((A.get(r['id']))['file']).stem, 'won': 'with' if n * 2 > len(v) else 'without', 'votes': f'{n} : {len(v) - n}', 'way': named(r)})
    left = (['with', 'without'] * len(rows))[:len(rows)]; random.Random(name).shuffle(left)  # 网页上谁在左边：各占一半，次序打乱
    for r, k in zip(rows, left): r['left'] = k
    win = sum(r['won'] == 'with' for r in rows); (OUT / 'pairs.json').write_text(json.dumps({'note': note.replace('{win}', str(win)).replace('{all}', str(len(rows))), 'rows': rows}, ensure_ascii=False, indent=1)); print('对比', win, '/', len(rows))

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).parent))
    from record_text import with_prompts
    names = re.search(r"^NOW = '([^']+)', '([^']+)'", (Path(__file__).parent / 'steps.py').read_text(), re.M).groups()
    recs = with_prompts(OUT / names[0])
    with ThreadPoolExecutor(8) as ex: made = sum(ex.map(thumb, recs))
    from steps import key; from PIL import Image as I; again = {}  # 只凭还原提示词重画过的，和原图一起看
    for p, r in recs.items():
        if (OUT / 'view/redraw').exists() and r.get('restore_prompt'):
            source, k = p.split('/'); f = next((ROOT / 'library' / source / k[:2]).glob(k + '.*')); w, h = I.open(f).size; name = key(r['restore_prompt'], w, h)
            if (OUT / 'view/redraw' / f'{name}.jpg').exists(): again[p] = name
    (OUT / 'redrawn.json').write_text(json.dumps(again)); print('有重画图的', len(again))
    (OUT / 'now.json').write_text(json.dumps({'library': names[0], 'cards': names[1]}, ensure_ascii=False)); print('新做缩略图', made, '当前', names)
    if len(sys.argv) > 4: pairs(*sys.argv[1:5])
