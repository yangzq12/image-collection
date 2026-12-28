"""按 data/picks.tsv 生成正式图片、缩略图和清单。可重复执行；网页里改过的标签会保留。"""
import json, shutil
from pathlib import Path
from PIL import Image, ImageOps
import io, imagehash
ROOT = Path(__file__).resolve().parent.parent; LIMIT = 3 * 1024 * 1024
tax = json.loads((ROOT / 'taxonomy.json').read_text())
ok = {a['id']: {k for g in a['groups'] for k in g['items']} | {'other', 'unsure'} for a in tax['axes']}
parts = tax['visual']['parts']
source = {}
for f in (ROOT / 'data/candidates').glob('*.jsonl'): source[f.stem] = [json.loads(l) for l in f.read_text().splitlines()]
listing = ROOT / 'data/pictures.json'
old = {p['id']: p for p in json.loads(listing.read_text())} if listing.exists() else {}

def jpeg(data):
    """原图已是合格 JPEG 就原样保留，不重复压缩；带拍摄信息、过大或其他格式的才转。从不放大。"""
    im = Image.open(io.BytesIO(data))
    if im.format == 'JPEG' and im.mode == 'RGB' and len(data) <= LIMIT and not im.getexif(): return data, im.size
    icc = im.info.get('icc_profile'); im = ImageOps.exif_transpose(im)
    if im.mode in ('RGBA', 'LA', 'P'): im = im.convert('RGBA'); flat = Image.new('RGB', im.size, 'white'); flat.paste(im, mask=im.getchannel('A')); im, icc = flat, None
    if im.mode != 'RGB': im, icc = im.convert('RGB'), None
    im.thumbnail((3600, 3600), Image.LANCZOS)
    for q in (93, 90, 86, 80):
        out = io.BytesIO(); im.save(out, 'JPEG', quality=q, subsampling=0, optimize=True, **({'icc_profile': icc} if icc else {}))
        if out.tell() <= LIMIT: break
    return out.getvalue(), im.size

done, hashes, bad = [], {}, []
for line in (ROOT / 'data/picks.tsv').read_text().splitlines():
    if not line or line.startswith('#'): continue
    f = line.split('|'); name, n = f[0].split(); r = source[name][int(n)]
    tags = dict(zip(('structure', 'purpose', 'scene', 'industry'), f[1:5])); look = dict(zip(parts, f[5].split()))
    bad += [f'{f[0]} {k}={v}' for k, v in tags.items() if v not in ok[k]] + [f'{f[0]} {k}={v}' for k, v in look.items() if v not in parts[k]['items']]
    if len(look) != 4: bad.append(f'{f[0]} 视觉标签不足')
    data, (w, h) = jpeg((ROOT / 'data/candidates' / name / r['key']).read_bytes())
    key = r['sha256'][:12]; (ROOT / f'images/{key}.jpg').write_bytes(data)
    im = Image.open(io.BytesIO(data)); im.draft('RGB', (900, 900)); im = im.convert('RGB'); seen = imagehash.phash(im)
    for k, v in hashes.items():
        if seen - v <= 6: bad.append(f'{f[0]} 与 {k} 几乎相同')
    hashes[f[0]] = seen; im.thumbnail((480, 480)); im.save(ROOT / f'thumbs/{key}.jpg', quality=82)
    p = {'id': key, 'source': name, 'pick': f[0], 'width': w, 'height': h, 'bytes': len(data), 'url': r.get('url'), 'title': r.get('title', ''), 'note': f[6], 'suggest': f[7] if len(f) > 7 else '', 'tags': {**tags, **look}}
    if old.get(key, {}).get('edited'): p['tags'] = old[key]['tags']; p['edited'] = True
    done.append(p)
listing.write_text(json.dumps(done, ensure_ascii=False, indent=1))
keep = {p['id'] for p in done}
for d in ('images', 'thumbs'):
    for f in (ROOT / d).glob('*.jpg'):
        if f.stem not in keep: f.unlink()
sizes = sorted(p['bytes'] for p in done); long = sorted(max(p['width'], p['height']) for p in done)
print(len(done), '张', len(keep), '个编号；MB 中位/最大/合计', *(round(x / 1048576, 2) for x in (sizes[len(sizes) // 2], sizes[-1], sum(sizes))), '；长边 最小/中位/最大', long[0], long[len(long) // 2], long[-1])
print('商品类', sum(p['tags']['industry'].startswith('goods') for p in done), '问题', bad or '无')
