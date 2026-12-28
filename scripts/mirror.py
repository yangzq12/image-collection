"""全量下载数据集到 datasets/<名称>/：python3 scripts/mirror.py chasm pitt cgl pku
可随时中断、重复执行：断点续传，每个文件按官方 sha256 核对后才算完成。剩余磁盘低于 200 GB 自动停。"""
import hashlib, json, shutil, sys, threading, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent / 'datasets'; FLOOR = 200 * 10**9
HOST = 'https://hf-mirror.com'  # 直连约 40 MB/s；走代理只有 2.4 MB/s
SETS = {  # 名称: (仓库, 只要哪些文件)。同一批图的重复副本不下载
    'chasm': ('Jingyi77/CHASM-Covert_Advertisement_on_RedNote', lambda n: n.endswith('.tar')),
    'pitt': ('creative-graphic-design/PittImageVideoAdsDataset', lambda n: n.startswith('image_ads/')),
    'cgl': ('creative-graphic-design/CGL-Dataset', lambda n: n.startswith('data/')),
    'pku': ('creative-graphic-design/PKU-PosterLayout', lambda n: n.startswith('data/')),
    'pexels-ads': ('RayyanAhmed9477/pexels-advertisement-photography', lambda n: n.startswith('data/')),
    'pexels': ('data-archetype/pexels_hq_diverse_2048', lambda n: n.startswith('buckets/') or n.endswith(('.csv', '.json'))),
}
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def ask(url, start=0):
    return direct.open(urllib.request.Request(url, headers={'User-Agent': 'image-collector/1.0', **({'Range': f'bytes={start}-'} if start else {})}), timeout=60)
lock = threading.Lock(); got = 0
def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while b := f.read(1 << 22): h.update(b)
    return h.hexdigest()
def one(job):
    global got
    name, repo, f = job; size = f.get('size') or 0; sha = (f.get('lfs') or {}).get('sha256')
    out = ROOT / name / f['rfilename']; part = out.with_name(out.name + '.part'); out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size == size: return None
    why = ''
    for turn in range(6):
        if shutil.disk_usage(ROOT).free < FLOOR: return f'{out.name} 磁盘不足，已停'
        try:
            have = part.stat().st_size if part.exists() else 0
            if have > size: part.unlink(); have = 0
            if have < size:
                with ask(f"{HOST}/datasets/{repo}/resolve/main/{f['rfilename']}", have) as r, part.open('ab' if have and r.status == 206 else 'wb') as w:
                    while b := r.read(1 << 20):
                        w.write(b)
                        with lock: got += len(b)
            if part.stat().st_size != size: raise OSError('大小不符')
            if sha and digest(part) != sha: part.unlink(); raise OSError('校验不符')
            part.replace(out); return None
        except Exception as e: why = repr(e)[:120]; time.sleep(3 * 2 ** turn)
    return f'{name}/{out.name} {why}'
for name in sys.argv[1:]:
    repo, want = SETS[name]; (ROOT / name).mkdir(parents=True, exist_ok=True)
    with ask(f'{HOST}/api/datasets/{repo}?blobs=true') as r: listing = json.load(r)['siblings']
    jobs = [(name, repo, f) for f in listing if want(f['rfilename'])] ; total = sum(j[2].get('size') or 0 for j in jobs)
    try: (ROOT / name / 'README.md').write_bytes(ask(f'{HOST}/datasets/{repo}/raw/main/README.md').read())
    except Exception: pass
    begin, got = time.time(), 0; print(f'{name} 开始 {len(jobs)} 个 {total / 1e9:.2f} GB', flush=True)
    with ThreadPoolExecutor(6) as e: bad = [x for x in e.map(one, jobs) if x]
    spent = time.time() - begin
    print(f'{name} 完成 {len(jobs) - len(bad)}/{len(jobs)}，{spent / 60:.1f} 分钟，{got / 1e6 / spent:.0f} MB/s', *bad, sep='\n  ' if bad else ' ', flush=True)
