"""观察记录 → 查询 → 辅助生图。同样的图片、要求、模型和序号只付一次钱：结果存在 data/observe/cache/，再次运行直接沿用。"""
import hashlib, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).parent)); import models as m
NOW = 'library.json', 'cards.json'  # 当前在用的记录和做法卡
ROOT, OUT = m.ROOT, m.OUT; CACHE = OUT / 'cache'; RULES = Path(__file__).parent / 'rules'
Image.MAX_IMAGE_PIXELS = 80_000_000

def S(**p): return {'type': 'object', 'properties': p, 'required': list(p), 'additionalProperties': False}
def L(x, most): return {'type': 'array', 'items': x, 'maxItems': most}
def E(*v): return {'type': 'string', 'enum': list(v)}
T = {'type': 'string'}; N = {'type': ['string', 'null']}
WAYS = ('展示', '讲解', '证明', '巧思', '感染')
# 先写意思，最后写画面
CASE = S(strength=E('明确', '含蓄', '只是呈现'), core=T, purpose=N, also=L(T, 3), way=E(*WAYS), idea=N, keys=L(S(see=T, why=T), 3), restore_prompt=T, unsure=N)

def rule(name): return next(f for d in (RULES, RULES.parent / 'test/rules') if (f := d / (name + '.md')).exists()).read_text()  # 旧版要求在 test/rules
def key(*parts): return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]
def kept(step, k, make):
    f = CACHE / step / (k + '.json')
    if f.exists(): return json.loads(f.read_text())
    v = make(); f.parent.mkdir(parents=True, exist_ok=True); p = f.with_suffix('.part'); p.write_text(json.dumps(v, ensure_ascii=False, indent=1)); p.replace(f); return v
def each(f, items, workers=16):
    """并行做，单个失败不影响其他；失败的返回 None 并打印原因。"""
    def one(x):
        try: return f(x)
        except m.OverBudget: raise
        except Exception as e: print('失败', str(x)[:80], str(e)[:200], flush=True)
    with ThreadPoolExecutor(workers) as p: return list(p.map(one, items))

def path(pid):
    s, k = pid.split('/'); return next((ROOT / 'library' / s / k[:2]).glob(k + '.*'))
def open_(f): return Image.open(f).convert('RGB')
def crops(im):
    """切成 2×2 块（长图沿长边切三块），略有重叠，放大到清楚。"""
    w, h = im.size; nx, ny = (2, 2) if .5 < w / h < 2 else ((1, 3) if h > w else (3, 1)); out = []
    for y in range(ny):
        for x in range(nx):
            a, b = w / nx, h / ny; c = im.crop((int(max(0, x * a - a * .08)), int(max(0, y * b - b * .08)), int(min(w, (x + 1) * a + a * .08)), int(min(h, (y + 1) * b + b * .08))))
            z = min(3, 1100 / max(c.size)); out.append(c.resize((int(c.width * z), int(c.height * z)), Image.LANCZOS) if z > 1 else c)
    return out

def measure(im):
    """量得出来的不让模型猜：平均亮度（0 到 100）、近黑和近白各占多少、占得最多的五种颜色。"""
    s = im.copy(); s.thumbnail((160, 160)); g = list(s.convert('L').getdata()); n = len(g); q = s.quantize(6, method=Image.Quantize.MEDIANCUT, kmeans=5, dither=Image.Dither.NONE); at, px, sum_ = list(q.getdata()), list(s.getdata()), {}
    for i, p in zip(at, px): t = sum_.setdefault(i, [0, 0, 0, 0]); t[0] += 1; t[1] += p[0]; t[2] += p[1]; t[3] += p[2]
    top = sorted(sum_.values(), reverse=True)[:5]  # 每团颜色取平均值
    return f"平均亮度 {sum(g) / n / 2.55:.0f}，近黑占 {sum(x < 40 for x in g) / n:.0%}，近白占 {sum(x > 225 for x in g) / n:.0%}，主要颜色 " + '、'.join('#%02x%02x%02x %d%%' % (*(round(v / c) for v in rgb), round(c * 100 / n)) for c, *rgb in top)
def small(im, side=224): c = im.copy(); c.thumbnail((side, side), Image.LANCZOS); return c
def write(pid, rules='look', n=0, effort='medium', model=None):
    """一张图写一条记录：缩小的图（远看）、整图、局部放大图、量出来的明暗和颜色一起给，一次写完。"""
    r = rule(rules); model = model or m.TEXT
    def go():
        im = open_(path(pid)); return m.ask('写记录', r, ['远看，缩小的整张图：', small(im), '整张图：', im, '同一张图的局部放大，从左到右、从上到下：', *crops(im), '量出来的：' + measure(im), '请写这张图的案例。'], CASE, effort, model)
    return json.loads(json.dumps(kept('write', key(pid, r, model, effort, n), go), ensure_ascii=False).replace('三分之四', '四分之三'))  # 模型常把「四分之三侧面」写反

from lookup import Library, plain

def route(need, cards, n=0, most=8, rules='route'):
    """让语言模型从全部办法的目录里挑：先说难在哪里，再挑 8 个，最后判断是不是根本不用绕弯。连着问一次约 ¥0.001，单独问一次约 ¥0.0025，比只用向量排准。返回（难处，不用绕弯，[卡的序号]）。"""
    r = rule(rules); K = '办法清单：\n' + '\n'.join(f"{i}. {c['name']}｜{c['when']}" for i, c in enumerate(cards, 1))
    a = kept('route', key(r, K, need, n), lambda: m.ask('挑办法', r, [K, f'需求：{need}'], S(hard=T, picks=L({'type': 'integer'}, most), plain={'type': 'boolean'}), 'low', wait=40))
    return a['hard'], a['plain'], [] if a['plain'] else [i - 1 for i in dict.fromkeys(a['picks']) if 0 < i <= len(cards)]

THINK = dict(message=T, ideas=L(S(source=T, picture=T), 4), pick={'type': 'integer'}, prompt=T)
def make(need, ratio, refs=None, rules='think', n=0, effort='medium', model=None):
    """先想几个画面，再选一个写成提示词。有 refs 就把查到的办法一起给，用 think-refs 这份要求。"""
    r = rule(rules); model = model or m.TEXT; out = S(plan=T, prompt=T) if rules.startswith('make') else S(**THINK)
    parts = [f'需求：{need}\n画幅：{ratio}'] + (['参考：\n' + json.dumps(refs, ensure_ascii=False, indent=1)] if refs else [])
    return kept('make', key(need, ratio, refs, r, model, effort, n), lambda: m.ask('写提示词', r, parts, out, effort, model))
def paint(prompt, ratio, n=0):
    f = OUT / 'pictures' / (key(prompt, ratio, n) + '.jpg'); return f if m.draw('辅助生图', prompt, ratio, f) else None
