"""还原提示词行不行？只凭文字重画，和原图并排看。
python observe/test/redraw.py <记录文件> <张数:种子 或 图片编号,…> <输出前缀>　　张数按来源平均抽，只抽文字和画面都有内容的"""
import random, sys; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; from steps import *; from PIL import ImageDraw
def pick(recs, n, seed):
    by = {}; ids = sorted(recs); random.Random(seed).shuffle(ids)
    for p in ids: by.setdefault(p.split('/')[0], []).append(p)
    out = []
    while len(out) < n and any(by.values()):
        for s in sorted(by): out += [by[s].pop()] if by[s] and len(out) < n else []
    return out
if __name__ == '__main__':
    from record_text import with_prompts
    recs = with_prompts(OUT / sys.argv[1])
    pids = pick(recs, *map(int, sys.argv[2].split(':'))) if ':' in sys.argv[2] else sys.argv[2].split(',')
    out = sys.argv[3]; b = m.spent()
    if any(not recs[p].get('restore_prompt') for p in pids):
        sys.exit('缺少本机还原提示词，未执行重画')
    def one(p):
        w, h = open_(path(p)).size; t = recs[p]['restore_prompt']; f = OUT / 'view/redraw' / f'{key(t, w, h)}.jpg'; f.parent.mkdir(parents=True, exist_ok=True)
        return p, f if f.exists() or m.draw('还原', t, m.nearest(w, h), f) else None
    R = [r for r in each(one, pids, 24) if r]; W, H = 470, 500
    for part in range(0, len(R), 6):
        g = R[part:part + 6]; A = Image.new('RGB', (W * 4 + 20, H * ((len(g) + 1) // 2)), 'white'); d = ImageDraw.Draw(A)
        for k, (p, f) in enumerate(g):
            for j, x in enumerate([path(p), f]):
                if not x: continue
                im = open_(x); im.thumbnail((W - 8, H - 22)); X, Y = (k % 2) * (W * 2 + 20) + j * W, (k // 2) * H; A.paste(im, (X, Y)); d.text((X + 3, Y + H - 18), f"{part + k} {'redraw' if j else 'original'} {p}", fill='black')
        A.save(f'{out}-{part // 6}.jpg', quality=86); print(f'{out}-{part // 6}.jpg')
    print(len(R), '张，画出', sum(bool(f) for _, f in R), '¥%.3f 累计 ¥%.2f' % (m.spent() - b, m.spent()))
