"""候选拼成总览图，便于人工挑选：python scripts/sheet.py <来源>"""
import json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
ROOT = Path(__file__).resolve().parent.parent; name = sys.argv[1]
rows = [json.loads(l) for l in (ROOT / f'data/candidates/{name}.jsonl').read_text().splitlines()]
for page in range(0, len(rows), 40):
    sheet = Image.new('RGB', (8 * 235, 5 * 262), 'white'); d = ImageDraw.Draw(sheet)
    for i, r in enumerate(rows[page:page + 40]):
        im = Image.open(ROOT / 'data/candidates' / name / r['key']); im.draft('RGB', (460, 460)); im = im.convert('RGB'); im.thumbnail((229, 240))
        x, y = i % 8 * 235, i // 8 * 262; sheet.paste(im, (x, y + 18)); d.text((x + 2, y + 1), f"{page + i}  {r['width']}x{r['height']}", fill='red', font_size=15)
    sheet.save(ROOT / f'data/candidates/{name}-{page // 40}.jpg', quality=82)
