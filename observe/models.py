"""模型调用：看图和写字、生图。密钥只从本文件夹的 .env 读，不打印；每次调用记在 data/observe/calls.jsonl，累计到上限就停。
价格按渠道标的数字直接当作元，不乘汇率。
付费的生图请求只发一次，不自动重发；语言模型只在限流或断线时再试一次。"""
import base64, io, json, threading, time, urllib.error, urllib.request
from pathlib import Path
from PIL import Image
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/observe'; OUT.mkdir(parents=True, exist_ok=True)
ENV = dict(l.split('=', 1) for l in ((ROOT / '.env').read_text().splitlines() if (ROOT / '.env').is_file() else []) if '=' in l and not l.startswith('#'))
ENV = {k.strip(): v.strip().strip('"\'') for k, v in ENV.items()}
TEXT = 'gpt-6.2-sol'; LOCK = threading.Lock(); LIMIT = 95.0; IMAGE = .0112
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def note(**row):
    with LOCK, (OUT / 'calls.jsonl').open('a') as f: f.write(json.dumps({'at': time.strftime('%F %T'), **row}, ensure_ascii=False) + '\n')

def spent():
    f = OUT / 'calls.jsonl'
    return sum(json.loads(l).get('yuan', 0) for l in f.read_text().splitlines()) if f.exists() else 0.0
class OverBudget(RuntimeError): pass
def allow():
    with LOCK:
        if spent() >= LIMIT: raise OverBudget(f'累计花费到 ¥{LIMIT}，停止')

def post(url, key, body, timeout):
    q = urllib.request.Request(url, json.dumps(body).encode(), {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'User-Agent': 'image-client/1.0'})
    try:
        with OPEN.open(q, timeout=timeout) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code} ' + e.read(300).decode('utf8', 'replace').replace(key, '***')) from None

def picture(im, side=1536):
    im = im.convert('RGB'); im.thumbnail((side, side)); b = io.BytesIO(); im.save(b, 'JPEG', quality=90)
    return {'type': 'input_image', 'detail': 'high', 'image_url': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()}

def ask(step, rules, parts, schema, effort='medium', model=TEXT, wait=240):
    """parts：文字或 PIL 图片，按顺序。返回符合 schema 的对象。"""
    content = [{'type': 'input_text', 'text': p} if isinstance(p, str) else picture(p) for p in parts]
    body = {'model': model, 'store': False, 'reasoning': {'effort': effort},
            'text': {'format': {'type': 'json_schema', 'name': 'answer', 'strict': True, 'schema': schema}},
            'input': [{'role': 'developer', 'content': [{'type': 'input_text', 'text': rules}]}, {'role': 'user', 'content': content}]}
    for attempt in (0, 1):
        allow()
        t = time.time()
        try:
            r = post('https://api.routio.ai/v1/responses', ENV['ROUTIO_LANGUAGE_KEY'], body, wait)
            text = ''.join(c.get('text', '') for o in r['output'] if o.get('type') == 'message' for c in o['content'])
            u = r['usage']; cached = (u.get('input_tokens_details') or {}).get('cached_tokens', 0)
            # Routio gpt-6.2-sol：每百万 token 输入 2、缓存 0.1、输出 10，×0.4 元
            yuan = ((u['input_tokens'] - cached) * 2 + cached * .1 + u['output_tokens'] * 10) / 1e6 * .4
            value = json.loads(text); note(step=step, ok=True, s=round(time.time() - t, 1), tokens=[u['input_tokens'], u['output_tokens']], yuan=round(yuan, 5)); return value
        except Exception as e:
            note(step=step, ok=False, s=round(time.time() - t, 1), error=str(e)[:300])
            if attempt or not any(k in str(e) for k in ('HTTP 429', 'HTTP 5', 'timed out', 'Remote', 'reset', 'Expecting')): raise
            time.sleep(5)

SIZES = {'1:1': (1254, 1254), '3:4': (1086, 1448), '4:3': (1448, 1086), '2:3': (1024, 1536), '3:2': (1536, 1024), '4:5': (1122, 1402), '5:4': (1402, 1122), '9:16': (941, 1672), '16:9': (1672, 941)}
def nearest(w, h): return min(SIZES, key=lambda k: abs(SIZES[k][0] / SIZES[k][1] - w / h))

def draw(step, prompt, ratio, file):
    """文生图一张，存到 file。已有就不再生成。"""
    file = Path(file)
    if file.exists(): return True
    allow(); t = time.time(); w, h = SIZES[ratio]
    try:
        r = post(ENV['API97_BASE_URL'].rstrip('/') + '/images/generations', ENV['API97_IMAGE_KEY'],
                 {'model': 'gpt-image-2.6-ext', 'prompt': prompt, 'size': f'{w}x{h}', 'aspect_ratio': ratio, 'quality': 'high', 'n': 1}, 400)
        d = r['data'][0]
        raw = base64.b64decode(d['b64_json'].split(',')[-1]) if d.get('b64_json') else OPEN.open(d['url'], timeout=120).read(40 << 20)
        im = Image.open(io.BytesIO(raw)).convert('RGB'); file.parent.mkdir(parents=True, exist_ok=True); im.save(file, 'JPEG', quality=92)
        note(step=step, ok=True, s=round(time.time() - t, 1), yuan=IMAGE, size=im.size); return True
    except Exception as e:
        note(step=step, ok=False, s=round(time.time() - t, 1), error=str(e)[:300]); return False
