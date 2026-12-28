"""从京东 AutoPP1M 清单选图并下载到 library/jd：
  python scripts/jd.py plan          定候选顺序，存 data/jd-plan.jsonl
  python scripts/jd.py get <张数>    下载到指定张数（可中断、重复执行），按画面去重，清单 library/jd.jsonl
每类均衡；八成取文字多的，两成取文字很少的；同类里各主体词轮流取，避免全是同款。"""
import collections, csv, hashlib, io, json, random, re, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
import imagehash
from PIL import Image
from shrink import LIB, ROOT, store
from jd_kinds import KINDS, kind
PLAN, LOG, LIST = ROOT / 'data/jd-plan.jsonl', ROOT / 'data/jd-got.jsonl', LIB / 'jd.jsonl'
BASE = 'http://img30.360buyimg.com/sku/'
MANY, FEW = 8000, 5000  # 第三列文字图的字节数，和文字面积相关度 0.9；两者之间的不取
def plan():
    random.seed(20261226); csv.field_size_limit(10**7); seen, said, cells = set(), set(), collections.defaultdict(lambda: collections.defaultdict(list)); n = 0
    with (ROOT / 'data/incoming/AutoPP1M.csv').open(newline='', encoding='utf-8', errors='replace') as f:
        for r in csv.reader(f):
            if len(r) < 4: continue
            n += 1; url, text = r[0].strip(), r[3].strip(); glyph = int(r[2].split('/')[5]); same = hashlib.md5(re.sub(r'\W+', ' ', text.lower())[:140].encode()).digest()
            group = 'many' if glyph >= MANY else 'few' if glyph <= FEW else ''
            if not group or url in seen or same in said: continue
            seen.add(url); said.add(same); k, w = kind(text); cells[(k, group)][w].append((url, glyph, text))
    out, stat = [], collections.defaultdict(dict)
    for (k, g), words in cells.items():
        for v in words.values(): random.shuffle(v)
        # 主体词轮流取：第几轮越靠前越先；常见词按平方根多给一些名额
        order = sorted((i / len(v) ** .5, random.random(), w, i) for w, v in words.items() for i in range(min(len(v), 12000)))[:14000]
        stat[k][g] = sum(map(len, words.values()))
        out += [{'kind': k, 'group': g, 'rank': j, 'word': w, 'url': words[w][i][0], 'glyph': words[w][i][1], 'text': words[w][i][2]} for j, (_, _, w, i) in enumerate(order)]
    PLAN.write_text('\n'.join(json.dumps(x, ensure_ascii=False) for x in out)); print('清单', n, '行，候选', len(out)); [print(' ', k, v) for k, v in sorted(stat.items())]
def quota(total, stock):
    """各格均分；不够的全取，剩下的名额再均分给其余的"""
    left, need, share = dict(stock), total, collections.Counter()
    for part, rate in (('many', .8), ('few', .2)):
        cells = {c: s for c, s in stock.items() if c[1] == part}; need = round(total * rate)
        while need > 0 and cells:
            each = max(1, need // len(cells))
            for c in list(cells):
                take = min(each, cells[c] - share[c], need); share[c] += take; need -= take
                if share[c] >= cells[c]: del cells[c]
                if not need: break
    return share
direct = urllib.request.build_opener(urllib.request.ProxyHandler({})); halt = threading.Event(); trouble = collections.deque(maxlen=200)
def load(row):
    if halt.is_set(): return None
    for turn in range(3):
        try:
            data = direct.open(urllib.request.Request(BASE + row['url'], headers={'User-Agent': 'image-collector/1.0'}), timeout=25).read(); trouble.append(0); break
        except urllib.error.HTTPError as e:
            if e.code == 404: return {'url': row['url'], 'state': 'gone'}
            trouble.append(1)
        except Exception: trouble.append(1)
        # 对方开始拒绝就整体停下，不硬试
        if len(trouble) == 200 and sum(trouble) > 100: halt.set(); return None
        time.sleep(4 * 3 ** turn)
    else: return None
    try:
        im = Image.open(io.BytesIO(data)); im.load(); key = hashlib.sha256(data).hexdigest()[:16]; look = str(imagehash.phash(im.convert('L')))
    except Exception: return {'url': row['url'], 'state': 'broken'}
    if min(im.size) < 500: return {'url': row['url'], 'state': 'small'}
    if im.format == 'JPEG' and im.mode == 'RGB' and len(data) < 250_000:  # 本来就小，原样保留
        path = LIB / 'jd' / key[:2] / f'{key}.jpg'; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        rec = {'id': key, 'source': 'jd', 'width': im.width, 'height': im.height, 'bytes': len(data), 'from': [*im.size, len(data)]}
    else:
        state, rec = store('jd', data, {})
        if not rec: return {'url': row['url'], 'state': state}
    return {'state': 'ok', 'look': look, **rec, **{k: row[k] for k in ('kind', 'group', 'word', 'glyph', 'url', 'text')}}
def get(total):
    cells = collections.defaultdict(list)
    for l in PLAN.open(): x = json.loads(l); cells[(x['kind'], x['group'])].append(x)
    share = quota(total, {c: int(len(v) * .9) for c, v in cells.items()}); got = {}
    if LOG.exists():
        for l in LOG.read_text().splitlines(): x = json.loads(l); got[x['url']] = x
    begin, new = time.time(), 0; tick = begin
    with LOG.open('a') as log, ThreadPoolExecutor(12) as e:
        for lap in range(8):
            keep = dedupe(got.values()); have = collections.Counter((x['kind'], x['group']) for x in keep)
            todo = []
            for c, n in share.items():
                short = n - have[c]
                if short > 0: todo += [x for x in cells[c] if x['url'] not in got][:short + (short // 25 if lap == 0 else short // 4) + 1]
            print(f'第 {lap + 1} 轮：已有 {len(keep)}，这轮取 {len(todo)}', flush=True)
            if not todo: break
            random.shuffle(todo)
            for i in range(0, len(todo), 600):
                for x in e.map(load, todo[i:i + 600]):
                    if x: got[x['url']] = x; new += 1; log.write(json.dumps(x, ensure_ascii=False) + '\n')
                log.flush()
                if time.time() - tick > 300: tick = time.time(); print(f'  新下 {new} 张，{new / (tick - begin):.0f} 张/秒，{(tick - begin) / 60:.0f} 分钟', flush=True)
                if halt.is_set(): print('对方开始拒绝请求，已停；稍后重跑会接着下', flush=True); break
            if halt.is_set(): break
    # 按轮次先后保留，超出的格子截掉
    cut, rows, spare = collections.Counter(), [], []
    for x in dedupe(got.values()):
        c = (x['kind'], x['group'])
        if cut[c] < share[c]: cut[c] += 1; rows.append(x)
        else: spare.append(x)
    # 个别格子候选用完仍不够时，用其他格子多下的补足
    rows = [{k: v for k, v in x.items() if k != 'state'} for x in rows + spare[:max(0, total - len(rows))]]
    part = LIB / 'jd.part'; part.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows)); part.replace(LIST)
    print('入库', len(rows), '张', f"{sum(r['bytes'] for r in rows) / 1e9:.2f} GB", dict(collections.Counter(x['state'] for x in got.values())), dict(collections.Counter(r['kind'] for r in rows)), flush=True)
    return halt.is_set()
def dedupe(rows):
    """同一张图或画面几乎一样（感知指纹差 4 位以内）只留先到的"""
    ids, bands, out = set(), collections.defaultdict(list), []
    for x in rows:
        if x['state'] != 'ok' or x['id'] in ids: continue
        h = int(x['look'], 16); near = [(i, h >> (i * 13) & (0x1fff if i < 4 else 0xfff)) for i in range(5)]
        if any((h ^ o).bit_count() <= 4 for b in near for o in bands[b]): continue
        ids.add(x['id']); out.append(x)
        for b in near: bands[b].append(h)
    return out
if __name__ == '__main__':
    if sys.argv[1] == 'plan': plan()
    else: sys.exit(1 if get(int(sys.argv[2])) else 0)
