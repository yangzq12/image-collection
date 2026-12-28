"""打分抽看：四大行依次为 文字多-高分、文字多-低分、文字少-高分、文字少-低分"""
import json, sys, statistics as st
from PIL import Image, ImageDraw
s = {}
for l in open('library/jd-score.jsonl'): x = json.loads(l); s[x['id']] = x['aesthetic']
R = [r for r in map(json.loads, open('library/jd.jsonl')) if s.get(r['id']) is not None]
for g in ('many', 'few'): v = [s[r['id']] for r in R if r['group'] == g]; print(g, len(v), '平均', round(st.mean(v), 2), '标准差', round(st.stdev(v), 2), '最低最高', min(v), max(v))
S = Image.new('RGB', (1920, 8 * 164), 'white'); d = ImageDraw.Draw(S); y = 0
for g in ('many', 'few'):
    q = sorted((r for r in R if r['group'] == g), key=lambda r: -s[r['id']])
    for part in (q[:24], q[-24:]):
        for i, r in enumerate(part):
            p = (i % 12 * 160, (y + i // 12) * 164); S.paste(Image.open(f"library/jd/{r['id'][:2]}/{r['id']}.jpg").convert('RGB').resize((158, 158)), p); d.rectangle((*p, p[0] + 30, p[1] + 13), fill='red'); d.text((p[0] + 3, p[1] + 1), f"{s[r['id']]:.2f}", fill='white')
        y += 2
S.save('data/score-sheet.jpg', quality=86)
