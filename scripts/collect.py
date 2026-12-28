"""取候选图：python scripts/collect.py chasm|pitt|pexels
先用 scripts/fetch.sh 缓存分片。候选存 data/candidates/<来源>/，清单存 data/candidates/<来源>.jsonl。"""
import io, json, re, sys, tarfile, hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
ROOT = Path(__file__).resolve().parent.parent
HF = 'https://huggingface.co/datasets/'
Image.MAX_IMAGE_PIXELS = 60_000_000

def raw(name): return (ROOT / 'data/raw' / name).read_bytes()

def members(data):
    """包里的文件，按前缀归到一起。只取了开头一段时，最后一个不完整的会被丢掉。"""
    group, name = {}, None
    try:
        for m in tarfile.open(fileobj=io.BytesIO(data), mode='r|'):
            key, rest = m.name.split('/')[-1].split('.', 1)
            if key != name:
                if group: yield name, group
                group, name = {}, key
            group[rest] = None
            f = tar_read(m, data)
            if f is None: return
            group[rest] = f
    except (tarfile.TarError, EOFError): return
    if group: yield name, group
def tar_read(m, data):
    part = data[m.offset_data:m.offset_data + m.size]
    return part if len(part) == m.size else None

def size(data):
    try:
        with Image.open(io.BytesIO(data)) as im: return im.size
    except Exception: return (0, 0)

def chasm():
    # 普通帖大多是聊天和评论截图，只取标记为软广的帖，每帖最多四张
    out = []
    for name in sorted(p.name for p in (ROOT / 'data/raw').glob('ads-*.tar')):
        for key, g in members(raw(name)):
            meta = json.loads(g.get('json') or b'{}')
            if str(meta.get('label')) != '1': continue
            for k, v in [(k, v) for k, v in sorted(g.items()) if k.endswith('jpg')][:4]:
                w, h = size(v)
                if max(w, h) >= 1080 and min(w, h) >= 700:
                    out.append((0, key + '-' + k.split('.')[0], v, {'title': str(meta.get('title') or '')[:60], 'url': f'{HF}Jingyi77/CHASM-Covert_Advertisement_on_RedNote'}))
    return out

def pitt():
    import pyarrow.parquet as pq
    repo = 'creative-graphic-design/PittImageVideoAdsDataset'
    def shard(n):
        t = pq.read_table(ROOT / f'data/raw/pitt-{n}.parquet', columns=['id', 'image', 'image_url'])
        out = []
        for r in t.to_pylist():
            v = r['image']['bytes']; w, h = size(v)
            if max(w, h) >= 1200 and min(w, h) >= 800: out.append((0, str(r['id']), v, {'url': r['image_url'] or f'{HF}{repo}'}))
        return out
    with ThreadPoolExecutor(3) as e: rows = [s for s in e.map(shard, [3, 47, 90])]
    return [r for s in rows for r in s[:45]]

def pexels():
    repo = 'data-archetype/pexels_hq_diverse_2048'
    goods = re.compile(r'\b(product|bottle|packag|perfume|cosmetic|skincare|sneaker|handbag|watch|jewelry|necklace|headphone|laptop|candle|chair|sofa|lamp|dish|cake|coffee|burger|dress|jacket)\w*', re.I)
    def shard(name):
        good, other = [], []
        for key, g in members(raw(f'pexels-{name}.tar')):
            v, text = g.get('jpg'), (g.get('txt') or b'').decode('utf8', 'ignore')
            if not v or max(size(v)) < 1600: continue
            hit = goods.search(text[:160])
            (good if hit else other).append((0, key[:20], v, {'title': text[:160], 'url': f'{HF}{repo}'}))
        return good[:14] + other[:14]
    with ThreadPoolExecutor(3) as e: return [r for s in e.map(shard, ['p832x1216', 'p1216x832', 'p896x1088', 'p1024x1024']) for r in s]

name = sys.argv[1]
folder = ROOT / 'data/candidates' / name; folder.mkdir(parents=True, exist_ok=True)
seen, lines = set(), []
for _, key, data, meta in {'chasm': chasm, 'pitt': pitt, 'pexels': pexels}[name]():
    digest = hashlib.sha256(data).hexdigest()
    if digest in seen: continue
    seen.add(digest)
    key = re.sub(r'[^\w-]', '_', key); w, h = size(data)
    (folder / key).write_bytes(data)
    lines.append({'key': key, 'source': name, 'sha256': digest, 'width': w, 'height': h, 'bytes': len(data), **meta})
(ROOT / f'data/candidates/{name}.jsonl').write_text('\n'.join(json.dumps(l, ensure_ascii=False) for l in lines))
print(name, len(lines), '张；长边中位', sorted(max(l['width'], l['height']) for l in lines)[len(lines)//2] if lines else 0)
