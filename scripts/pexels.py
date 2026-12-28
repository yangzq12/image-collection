"""Pexels 23.4 万张里的高分图，边下边压成小图：.venv/bin/python scripts/pexels.py [分片名片段]
选图：质量分前 30%，另加每个画面小类的前 10 名，保证各类都有。原图不落盘，小图存 library/pexels，清单 library/pexels.jsonl。
全部图片的描述和分数存 library/pexels-all.jsonl，以后想多取可以先在里面挑。可中断、重复执行，分片核对官方 sha256。"""
import collections, csv, hashlib, json, os, sys, tarfile, time, urllib.request, shutil
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shrink import LIB, SRC, store
INFO, PARTS = SRC / 'pexels', LIB / 'pexels-parts'
URL = 'https://hf-mirror.com/datasets/data-archetype/pexels_hq_diverse_2048/resolve/main/buckets/'
rows = {r['key']: r for r in csv.DictReader((INFO / 'source_metadata.csv').open())}
for r in rows.values(): r['score'] = float(r['preview_topiq'])
line = sorted((r['score'] for r in rows.values()), reverse=True)[int(len(rows) * .3)]
groups = collections.defaultdict(list)
for r in rows.values(): groups[r['cluster']].append(r)
wanted = {k for k, r in rows.items() if r['score'] >= line} | {r['key'] for g in groups.values() for r in sorted(g, key=lambda r: -r['score'])[:10]}

class Hashed:
    def __init__(self, r): self.r, self.h = r, hashlib.sha256()
    def read(self, n=-1): b = self.r.read(n); self.h.update(b); return b
def shard(name, info):
    note = PARTS / (name.replace('/', '_')[:60] + '.jsonl')
    if note.exists(): return name, 0, 0, ''
    os.nice(5) if os.nice(0) < 5 else None
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({})); why = ''
    for turn in range(6):
        if shutil.disk_usage(LIB).free < 200 * 10**9: return name, 0, 0, '磁盘不足，已停'
        seen = {}
        try:
            with direct.open(urllib.request.Request(URL + name, headers={'User-Agent': 'image-collector/1.0'}), timeout=60) as r:
                src = Hashed(r)
                with tarfile.open(fileobj=src, mode='r|') as t:
                    for m in t:
                        key, ext = m.name.rsplit('/', 1)[-1].split('.', 1); row = rows.get(key); one = seen.setdefault(key, {'key': key})
                        if ext == 'jpg':
                            if key in wanted:
                                state, rec = store('pexels', t.extractfile(m).read(), {}); one['state'] = state
                                if rec: one['rec'] = rec
                        elif ext == 'txt': one['text'] = t.extractfile(m).read().decode('utf8', 'ignore').strip()
                        elif ext == 'json': one['layout'] = json.loads(t.extractfile(m).read()).get('layout')
                        if row: one.update(score=row['score'], cluster=int(row['cluster']), pexels_photo_id=int(row['pexels_photo_id']), photographer=row['photographer'])
                while src.read(1 << 20): pass
            if src.h.hexdigest() != info['sha256']: raise OSError('校验不符')
            if len(seen) != info['num_samples']: raise OSError(f"张数不符 {len(seen)}/{info['num_samples']}")
            part = note.with_suffix('.part'); part.write_text('\n'.join(json.dumps(s, ensure_ascii=False) for s in seen.values())); part.replace(note)
            return name, len(seen), sum('rec' in s for s in seen.values()), ''
        except Exception as e: why = repr(e)[:120]; time.sleep(3 * 2 ** turn)
    return name, 0, 0, f'{name} {why}'
def merge():
    n = size = 0; ids = set()
    with (LIB / 'pexels.part').open('w') as a, (LIB / 'pexels-all.part').open('w') as b:
        for f in sorted(PARTS.glob('*.jsonl')):
            for s in map(json.loads, f.read_text().splitlines()):
                rec = s.pop('rec', None); s.pop('state', None)
                if rec and rec['id'] not in ids:
                    ids.add(rec['id']); n += 1; size += rec['bytes']; a.write(json.dumps({**rec, **s}, ensure_ascii=False) + '\n')
                s.pop('layout', None); b.write(json.dumps({**s, 'id': rec['id'] if rec else None}, ensure_ascii=False) + '\n')
    (LIB / 'pexels.part').replace(LIB / 'pexels.jsonl'); (LIB / 'pexels-all.part').replace(LIB / 'pexels-all.jsonl')
    print(f'合并完成：{n} 张，{size / 1e9:.2f} GB', flush=True)
if __name__ == '__main__':
    only = sys.argv[1] if len(sys.argv) > 1 else ''; PARTS.mkdir(parents=True, exist_ok=True)
    jobs = [(f"{b}/{s['name']}", s) for b, v in json.loads((INFO / 'manifest.json').read_text())['buckets'].items() for s in v['shards'] if only in f"{b}/{s['name']}"]
    print(f'分数线 {line:.3f}，要取 {len(wanted)} 张，分片 {len(jobs)} 个 {sum(s["bytes"] for _, s in jobs) / 1e9:.1f} GB', flush=True)
    begin, done, kept, bad, byte = time.time(), 0, 0, [], 0; sizes = {n: s['bytes'] for n, s in jobs}
    with ProcessPoolExecutor(8) as e:
        for i, f in enumerate(as_completed([e.submit(shard, *j) for j in jobs]), 1):
            name, a, b, w = f.result(); done += a; kept += b; bad += [w] if w else []; byte += sizes[name] if a else 0
            if i % 10 == 0 or i == len(jobs): print(f'{i}/{len(jobs)} 分片，看过 {done}，留下 {kept}，{byte / 1e6 / (time.time() - begin):.0f} MB/s，{(time.time() - begin) / 60:.1f} 分钟', *bad, flush=True)
    merge(); sys.exit(1 if bad else 0)
