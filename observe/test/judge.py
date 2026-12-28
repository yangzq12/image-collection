"""盲选：把两组图拼成左右并排的图，顺序随机；另出一份左右对调的，抵消偏左偏右的习惯。答案存在 judge-keys/，评判看不到。
python observe/test/judge.py ask <轮次> <x|y>　请另一家的模型按同一份要求选一遍，存成 <x|y>-gpt.json
python observe/test/judge.py score <轮次> …　　读各评判的结果，算出每个需求谁胜；几个轮次一起写就合起来算，本家评判和另一家模型分开报。"""
import json, random, sys
from pathlib import Path
from PIL import Image, ImageDraw
OUT = Path(__file__).resolve().parents[2] / 'data/observe'

def build(name, rows, seed=1):
    """rows：[{'id','need','a':文件,'b':文件}]，a 是对照，b 是待验证的一方。"""
    R = random.Random(f'{name}{seed}'); D = OUT / 'judge' / name; key = {}
    for v in ('x', 'y'): (D / v).mkdir(parents=True, exist_ok=True)
    for r in rows:
        left = R.random() < .5; key[r['id']] = {'x': 'ab' if left else 'ba', 'y': 'ba' if left else 'ab'}
        for v in ('x', 'y'):
            ims = [Image.open(r[c]).convert('RGB') for c in key[r['id']][v]]
            h = 900; ims = [i.resize((round(i.width * h / i.height), h), Image.LANCZOS) for i in ims]
            S = Image.new('RGB', (ims[0].width + ims[1].width + 30, h), 'white'); S.paste(ims[0], (0, 0)); S.paste(ims[1], (ims[0].width + 30, 0)); S.save(D / v / f"{r['id']}.jpg", quality=90)
    (D / 'needs.json').write_text(json.dumps({r['id']: r['need'] for r in rows}, ensure_ascii=False, indent=1))
    K = OUT / 'judge-keys'; K.mkdir(exist_ok=True); (K / f'{name}.json').write_text(json.dumps(key))
    return D

def score(name):
    """评判文件名 <x|y>-<谁>.json：{id: {pick:左|右, clear, idea, finish: 左|右|平, why}}"""
    key = json.loads((OUT / 'judge-keys' / f'{name}.json').read_text()); need = json.loads((OUT / 'judge' / name / 'needs.json').read_text())
    J = {f.stem: json.loads(f.read_text()) for f in sorted((OUT / 'judge' / name).glob('[xy]-*.json'))}; win = {}; dims = {}
    side = lambda who, i, s: None if s not in ('左', '右') else key[i][who[0]][0 if s == '左' else 1]
    for i in key:
        votes = {w: side(w, i, j[i]['pick']) for w, j in J.items() if i in j}; b = sum(v == 'b' for v in votes.values()); win[i] = 'b' if b * 2 > len(votes) else 'a'
        for d in ('clear', 'idea', 'finish'):
            for w, j in J.items():
                if i in j and d in j[i]: s = side(w, i, j[i][d]); dims.setdefault(d, []).append(s)
        print(i, '胜' if win[i] == 'b' else '负', ''.join('●' if v == 'b' else '○' for v in votes.values()), need[i][:44], '｜', ' / '.join(j[i].get('why', '')[:60] for w, j in J.items() if i in j))
    n = len(win); b = sum(v == 'b' for v in win.values()); from math import comb
    print(f"\n待验证的一方胜 {b}/{n}（没有差别时碰巧达到的机会 {sum(comb(n, k) for k in range(b, n + 1)) / 2 ** n:.1%}）")
    for w, j in J.items(): print(w, '选它', sum(side(w, i, j[i]['pick']) == 'b' for i in j), '/', len(j), ' 选左', sum(j[i]['pick'] == '左' for i in j))
    ws = list(J);
    for p in range(len(ws)):
        for q in range(p + 1, len(ws)): print(ws[p], ws[q], '一致', sum(side(ws[p], i, J[ws[p]][i]['pick']) == side(ws[q], i, J[ws[q]][i]['pick']) for i in key if i in J[ws[p]] and i in J[ws[q]]), '/', n)
    for d, v in dims.items(): print({'clear': '更明白', 'idea': '想法更好', 'finish': '完成度更高'}[d], '它', v.count('b'), '对照', v.count('a'), '平', v.count(None))
    return win
def ask(name, v):
    sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; from steps import S, E, T, each, key as hash_, kept; import models as m
    D = OUT / 'judge' / name; need = json.loads((D / 'needs.json').read_text()); side = E('左', '右', '平')
    r = (OUT / 'judge/README.md').read_text().split('每个轮次文件夹里')[0] + '下面是一个需求，和为它做的左右两幅图。' + '假设你只能' + (OUT / 'judge/README.md').read_text().split('假设你只能')[1].split('每题都必须')[0] + '必须选一张，不能弃权。clear 是谁更让人明白，idea 是谁的想法更好，finish 是谁的完成度更高，why 用一句话说为什么选它、另一张差在哪。'
    out = each(lambda i: (i, kept('judge', hash_(name, v, i, r, need[i]), lambda: m.ask('评判', r, [f'需求：{need[i]}', Image.open(D / v / f'{i}.jpg')], S(why=T, clear=side, idea=side, finish=side, pick=E('左', '右'))))), list(need), 20)
    (D / f'{v}-gpt.json').write_text(json.dumps(dict(x for x in out if x), ensure_ascii=False, indent=1)); print(sum(bool(x) for x in out), '/', len(need), '累计 ¥%.2f' % m.spent())
if __name__ == '__main__' and sys.argv[1:2] == ['ask']: ask(*sys.argv[2:4])
def total(names, skip=()):
    """几个轮次合起来：每种评判选待验证的一方多少次，三个方面各多少。最后可以写 -06,11 去掉几题。"""
    from math import comb; t = {}
    for name in names:
        key = json.loads((OUT / 'judge-keys' / f'{name}.json').read_text())
        for f in sorted((OUT / 'judge' / name).glob('[xy]-*.json')):
            for i, r in json.loads(f.read_text()).items():
                if i in skip: continue
                who = '另一家模型' if 'gpt' in f.stem else '本家评判'; b = lambda s: None if s not in ('左', '右') else key[i][f.stem[0]][0 if s == '左' else 1] == 'b'; x = t.setdefault(who, {'选它': [0, 0], 'clear': [0, 0], 'idea': [0, 0], 'finish': [0, 0]})
                x['选它'][0] += b(r['pick']); x['选它'][1] += 1
                for d in ('clear', 'idea', 'finish'):
                    v = b(r.get(d)); x[d][0] += v is True; x[d][1] += v is False
    for who, x in t.items():
        k, n = x['选它']; print(f"{who}：选它 {k}/{n} = {k / n:.0%}（没有差别时碰巧达到的机会 {sum(comb(n, j) for j in range(k, n + 1)) / 2 ** n:.1%}）　更明白 {x['clear'][0]}:{x['clear'][1]}　想法 {x['idea'][0]}:{x['idea'][1]}　完成度 {x['finish'][0]}:{x['finish'][1]}")
if __name__ == '__main__' and sys.argv[1:2] == ['score']: score(sys.argv[2]) if len(sys.argv) == 3 else total([a for a in sys.argv[2:] if a[0] != '-'], ','.join(a[1:] for a in sys.argv[2:] if a[0] == '-').split(','))
