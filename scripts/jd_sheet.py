"""每个品类抽看：上排文字多，下排文字少。python scripts/jd_sheet.py <页>"""
import json, random, sys, glob, collections
from PIL import Image, ImageDraw, ImageFont
F = ImageFont.truetype([x for x in glob.glob('/usr/share/fonts/**/*', recursive=True) if 'CJK' in x or 'wqy' in x][0], 17); random.seed(len(open('library/jd.jsonl').readline()))
g = collections.defaultdict(list)
for l in open('library/jd.jsonl'): r = json.loads(l); g[(r['kind'], r['group'])].append(r)
kinds = sorted({k for k, _ in g}); S = Image.new('RGB', (1960, 11 * 166), 'white'); d = ImageDraw.Draw(S)
for y, k in enumerate(kinds[int(sys.argv[1]) * 11:][:11]):
    d.text((2, y * 166 + 70), k, font=F, fill='red')
    for x, r in enumerate(random.sample(g[(k, 'many')], min(8, len(g[(k, 'many')]))) + random.sample(g[(k, 'few')], min(3, len(g[(k, 'few')])))):
        im = Image.open(f"library/jd/{r['id'][:2]}/{r['id']}.jpg").convert('RGB').resize((162, 162)); S.paste(im, (120 + x * 166 + (12 if x > 7 else 0), y * 166))
S.save(f'data/jd-sheet-{sys.argv[1]}.jpg', quality=85)
