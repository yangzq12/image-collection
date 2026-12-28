"""把 datasets/ 里的数据集转成够看清的小图：.venv/bin/python scripts/shrink.py chasm pitt cgl pku pexels-ads
图片存 library/<来源>/<前两位>/<编号>.jpg，说明存 library/<来源>.jsonl。编号取原图 sha256，相同图片只存一份。
每张不超过约 120 万像素、JPEG 80；本来就小的原样保留，不放大。长边不足 500 的看不清，不收。"""
import collections, glob, hashlib, io, json, os, sys, tarfile, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pyarrow.parquet as pq
from PIL import Image, ImageOps
Image.MAX_IMAGE_PIXELS = 120_000_000
ROOT = Path(__file__).resolve().parent.parent; SRC, LIB = ROOT / 'datasets', ROOT / 'library'
AREA, QUALITY = 1_200_000, 80

def store(name, data, meta):
    key = hashlib.sha256(data).hexdigest()[:16]
    try:
        im = Image.open(io.BytesIO(data)); im.load(); w, h = im.size
        if max(w, h) < 500: return 'small', None
        plain = im.format == 'JPEG' and im.mode == 'RGB' and not im.getexif()
        im = ImageOps.exif_transpose(im)
        if im.mode in ('RGBA', 'LA', 'P', 'PA'): im = im.convert('RGBA'); flat = Image.new('RGB', im.size, 'white'); flat.paste(im, mask=im.getchannel('A')); im = flat
        im = im.convert('RGB'); k = (AREA / (im.width * im.height)) ** .5
        if k < 1: im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        out = io.BytesIO(); im.save(out, 'JPEG', quality=QUALITY, optimize=True); out = out.getvalue()
        if plain and len(data) <= len(out): out, size = data, (w, h)
        else: size = im.size
    except Exception: return 'broken', None
    path = LIB / name / key[:2] / f'{key}.jpg'; path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f'.{os.getpid()}'); part.write_bytes(out); part.replace(path)
    return 'ok', {'id': key, 'source': name, 'width': size[0], 'height': size[1], 'bytes': len(out), 'from': [w, h, len(data)], **meta}

def chasm(path):
    group = collections.defaultdict(dict)
    with tarfile.open(path) as t:
        for m in t:
            if m.isfile(): key, ext = m.name.rsplit('/', 1)[-1].split('.', 1); group[key][ext] = t.extractfile(m).read()
    for key, g in group.items():
        d = json.loads(g.get('json') or b'{}'); n = 0
        for ext in sorted(g):
            if ext.endswith('jpg'): yield g[ext], {'post': d.get('id'), 'ad': str(d.get('label')) == '1', 'order': n, 'title': d.get('title') or '', 'text': d.get('description') or ''}; n += 1
def table(path, image, others, make):
    f = pq.ParquetFile(path)
    for batch in f.iter_batches(32, columns=[image, *others]):
        for r in batch.to_pylist():
            if r[image]: yield (r[image]['bytes'] if isinstance(r[image], dict) else r[image]), make(r)
pitt = lambda p: table(p, 'image', ['id', 'image_url', 'topics', 'sentiments', 'strategies', 'slogans', 'qa_action', 'qa_reason'], lambda r: {('origin' if k == 'id' else k): v for k, v in r.items() if k != 'image' and v})
cgl = lambda p: table(p, 'image', ['file_name', 'annotations'], lambda r: {'file': r['file_name'], 'layout': r['annotations']})
pku = lambda p: table(p, 'original_poster', ['annotations'], lambda r: {'layout': r['annotations']})
def picked():
    """主题内按审美分从高到低，各主题轮流取，取满 1 万张"""
    t = pq.read_table(glob.glob(str(SRC / 'pexels-ads/data/*.parquet'))[0], columns=['text', 'aesthetic_score']).to_pylist()
    g = collections.defaultdict(list)
    for i, r in enumerate(t): g[r['text']].append((-(r['aesthetic_score'] or 0), i))
    for v in g.values(): v.sort()
    turn = [(n, k, v[n][1]) for k, v in g.items() for n in range(len(v))]
    return {i for _, _, i in sorted(turn)[:10000]}
def pexels_ads(path):
    keep, i = picked(), -1
    for data, meta in table(path, 'image', ['text', 'aesthetic_score', 'caption_long', 'caption_short'], lambda r: {'theme': r['text'], 'score': r['aesthetic_score'], 'text': r['caption_long'], 'short': r['caption_short']}):
        i += 1
        if i in keep: yield data, meta
# CGL、PKU 的 test 部分是去掉文字的底图，没有版式可学，不收
READ = {'chasm': (chasm, '*/*.tar'), 'pitt': (pitt, 'image_ads/*.parquet'), 'cgl': (cgl, 'data/[tv][ra]*.parquet'), 'pku': (pku, 'data/train*.parquet'), 'pexels-ads': (pexels_ads, 'data/*.parquet')}
def work(job):
    name, path = job; os.nice(10); out, count = [], collections.Counter()
    for data, meta in READ[name][0](path):
        state, row = store(name, data, meta); count[state] += 1
        if row: out.append(row)
    return out, count
if __name__ == '__main__':
    LIB.mkdir(exist_ok=True)
    with ProcessPoolExecutor(24) as e:
        for name in sys.argv[1:]:
            begin, rows, count = time.time(), {}, collections.Counter()
            for out, c in e.map(work, [(name, str(p)) for p in sorted((SRC / name).glob(READ[name][1]))]):
                count += c
                for r in out: rows.setdefault(r['id'], r)
            part = LIB / f'{name}.part'; part.write_text('\n'.join(json.dumps(r, ensure_ascii=False, default=str) for r in rows.values())); part.replace(LIB / f'{name}.jsonl')
            print(f"{name}: 存 {len(rows)} 张（重复 {count['ok'] - len(rows)}，太小 {count['small']}，损坏 {count['broken']}），{sum(r['bytes'] for r in rows.values()) / 1e9:.2f} GB，平均 {sum(r['bytes'] for r in rows.values()) // max(1, len(rows)) // 1024} KB，{time.time() - begin:.0f} 秒", flush=True)
