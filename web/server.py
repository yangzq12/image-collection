"""独立的图片查看服务：python -I web/server.py。只读写本文件夹，不依赖项目其他代码。
/library 是图片知识库：图片、记录、做法卡和对比；一句话找办法时转给本机 3396 的 observe/serve.py。
密码在 data/password.txt（首次启动自动生成）。"""
import base64, gzip, hmac, json, os, re, secrets, shutil, sys, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "web"), str(ROOT / "observe")]
import thinking
from record_text import with_prompts

DATA = ROOT / 'data'; PICTURES = DATA / 'pictures.json'; MARKS = DATA / 'marks.json'; SECRET = DATA / 'password.txt'
PORT = int(os.environ.get('PORT', '3395'))
HOST = os.environ.get('GALLERY_HOST', '0.0.0.0')
LIBRARY_PORT = int(os.environ.get('LIBRARY_PORT', '3396'))
if HOST not in ('0.0.0.0', '127.0.0.1'):
    raise ValueError('请使用本机地址')
LOCK = threading.Lock()
if not SECRET.exists():
    with os.fdopen(os.open(SECRET, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as f:
        f.write(secrets.token_urlsafe(18))
PASSWORD = SECRET.read_text().strip()
if not PASSWORD:
    raise RuntimeError('访问密码为空，已停止启动')

def load(path, empty): return json.loads(path.read_text()) if path.exists() else empty
def save(path, value):
    part = path.with_suffix('.part'); part.write_text(json.dumps(value, ensure_ascii=False, indent=1)); part.replace(path)
def allowed(taxonomy):
    out = {a['id']: {k for g in a['groups'] for k in g['items']} for a in taxonomy['axes']}
    out.update({k: set(p['items']) for k, p in taxonomy['visual']['parts'].items()})
    return out

OBSERVE = DATA / 'observe'; PICKS = OBSERVE / 'picks.json'; _lib = {}
def library():
    """知识库的内容，文件变了才重新读。data/observe/now.json 写着当前用哪两份文件。"""
    now = load(OBSERVE / 'now.json', {})
    files = [OBSERVE / now[k] for k in ('library', 'cards')]
    files += [OBSERVE / 'pairs.json', OBSERVE / 'redrawn.json', PICKS, OBSERVE / 'restore-prompts.json']
    at = [f.stat().st_mtime if f.exists() else 0 for f in files]
    if _lib.get('at') != at:
        recs = with_prompts(files[0])
        cards, pairs = load(files[1], []), load(files[2], {'note': '', 'rows': []})
        again = load(files[3], {})
        for c in cards: c['examples'] = [f"{recs[p]['core'].rstrip('。')} → {recs[p]['idea']}" for p in c['cases'][:3] if p in recs]
        _lib.update(at=at, recs=recs, cards=cards, again=again, drawn={r[k] for r in pairs['rows'] for k in ('with', 'without')}, page={'records': {p: [r['core'], r['way'], int(p in again)] for p, r in recs.items()}, 'cards': cards, 'pairs': pairs, 'picks': load(PICKS, {})})
    return _lib

INCOMING = DATA / 'incoming'; MOST = 60 * 10**9
UPLOAD = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>上传</title>
<body style="font:16px system-ui;max-width:520px;margin:60px auto;padding:0 20px;color:#35424f"><input type="file" id="f" aria-label="选择文件"><p id="s" role="status"></p>
<script>const f=document.querySelector('#f'),s=document.querySelector('#s');f.onchange=()=>{const x=new XMLHttpRequest(),a=f.files[0];if(!a)return;f.disabled=true
x.open('PUT','/upload/'+encodeURIComponent(a.name));x.setRequestHeader('X-Upload','1');x.upload.onprogress=e=>s.textContent='上传中 '+Math.floor(e.loaded/e.total*100)+'%'
x.onload=()=>{f.disabled=false;s.textContent=x.status===200?'已收到：'+a.name:'没有上传成功（'+x.status+'），请再试'};x.onerror=()=>{f.disabled=false;s.textContent='连接断了，请再试'};x.send(a)}</script></html>'''

class Handler(BaseHTTPRequestHandler):
    server_version = 'gallery'
    def log_message(self, *a): pass
    def reply(self, code, body=b'', kind='application/json; charset=utf-8', **head):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        if len(body) > 8192 and (kind.startswith("text/") or kind.startswith("application/json")):
            head["Vary"] = "Accept-Encoding"
            if "gzip" in self.headers.get("Accept-Encoding", ""):
                body = gzip.compress(body, compresslevel=4)
                head["Content_Encoding"] = "gzip"
        head["X_Frame_Options"] = "DENY"
        self.send_response(code)
        for k, v in {'Content-Type': kind, 'Content-Length': str(len(body)), 'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex', 'Referrer-Policy': 'no-referrer', **{k.replace('_', '-'): v for k, v in head.items()}}.items(): self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            try: self.wfile.write(body)
            except (ConnectionResetError, BrokenPipeError): pass
    def entered(self):
        try: given = base64.b64decode(self.headers.get('Authorization', '').removeprefix('Basic ')).split(b':', 1)[1]
        except Exception: given = b''
        if hmac.compare_digest(given, PASSWORD.encode()): return True
        self.reply(401, {'error': '需要密码'}, WWW_Authenticate='Basic realm="gallery", charset="UTF-8"'); return False
    def do_GET(self):
        if not self.entered(): return
        path = urlparse(self.path).path
        if path == '/think' or path.startswith(('/think/', '/api/think/')):
            return thinking.get(self, path)
        if path == '/': return self.reply(200, (ROOT / 'web/index.html').read_bytes(), 'text/html; charset=utf-8', Cache_Control='no-cache')
        if path == '/api/pictures':
            with LOCK: return self.reply(200, {'taxonomy': load(ROOT / 'taxonomy.json', {}), 'pictures': load(PICTURES, []), 'marks': load(MARKS, {})}, Cache_Control='no-store')
        if path == '/upload': return self.reply(200, UPLOAD.encode(), 'text/html; charset=utf-8', Cache_Control='no-store')
        if path == '/library': return self.reply(200, (ROOT / 'web/library.html').read_bytes(), 'text/html; charset=utf-8', Cache_Control='no-cache')
        part = path.strip('/').split('/')
        if part[0] in ('api', 'small', 'big', 'drawn', 'again'):
            with LOCK: lib = library()
            if path == '/api/library':
                return self.reply(200, {**lib['page'], 'photos': (OBSERVE / 'thumbs').is_dir()}, Cache_Control='no-store')
            pid = '/'.join(part[-2:]).removesuffix('.jpg')
            if part[:2] == ['api', 'record'] and pid in lib['recs']: return self.reply(200, {**lib['recs'][pid], 'cards': [{k: c[k] for k in ('name', 'when', 'how')} for c in lib['cards'] if pid in c['cases']]}, Cache_Control='no-store')
            file = None
            if part[0] in ('small', 'big') and pid in lib['recs']:
                source, key = pid.split('/'); file = OBSERVE / 'thumbs' / source / (key + '.jpg') if part[0] == 'small' else next((ROOT / 'library' / source / key[:2]).glob(key + '.*'), None)
            if part[0] == 'again' and pid in lib['again']: file = OBSERVE / 'view/redraw' / (lib['again'][pid] + '.jpg')
            if part[0] == 'drawn' and part[-1].removesuffix('.jpg') in lib['drawn']: file = OBSERVE / 'pictures' / part[-1]
            if file and file.is_file(): return self.reply(200, file.read_bytes(), {'.png': 'image/png', '.webp': 'image/webp'}.get(file.suffix, 'image/jpeg'), Cache_Control='private, max-age=86400')
        # 只按清单里的编号取文件，不接受路径
        if len(part) == 2 and part[0] in ('images', 'thumbs') and part[1].removesuffix('.jpg').isalnum():
            file = ROOT / part[0] / (part[1].removesuffix('.jpg') + '.jpg')
            if file.is_file(): return self.reply(200, file.read_bytes(), 'image/jpeg', Cache_Control='private, max-age=86400')
        self.reply(404, {'error': '没有找到'})
    do_HEAD = do_GET
    def do_PUT(self):
        # 只存到 data/incoming，不解压不执行；自定义请求头让别的网站无法借用登录状态
        if not self.entered(): return
        path = urlparse(self.path).path; name = re.sub(r'[^\w.-]+', '_', unquote(path.removeprefix('/upload/')))[-120:].lstrip('.')
        size = int(self.headers.get('Content-Length') or 0); self.close_connection = True
        if not path.startswith('/upload/') or not name or self.headers.get('X-Upload') != '1' or not 0 < size <= MOST: return self.reply(400, {'error': '内容不正确'})
        if shutil.disk_usage(DATA).free - size < 200 * 10**9: return self.reply(507, {'error': '磁盘不足'})
        INCOMING.mkdir(exist_ok=True); part = INCOMING / f'{secrets.token_hex(4)}.part'; left = size
        try:
            with part.open('wb') as f:
                while left and (b := self.rfile.read(min(left, 1 << 20))): f.write(b); left -= len(b)
            if left: raise OSError('没收全')
            out = INCOMING / name
            if out.exists(): out = INCOMING / f'{secrets.token_hex(3)}-{name}'
            part.replace(out)
        except OSError: part.unlink(missing_ok=True); return
        self.reply(200, {'name': out.name})
    def do_POST(self):
        if not self.entered(): return
        # 只收 JSON：别的网站的表单发不出这个类型，避免被借用登录状态
        if self.headers.get_content_type() != 'application/json': return self.reply(415, {'error': '只接受 JSON'})
        try:
            size = int(self.headers.get('Content-Length', 0))
            maximum = 128 * 1024 if self.path in ('/api/think/guide-step', '/api/think/trial-submit', '/api/think/proof') else 9999
            if not 0 < size <= maximum:
                self.close_connection = True
                if size > maximum:
                    return self.reply(413, {'error': '提交内容过大，请精简本步答案'})
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if self.path.startswith('/api/think/'):
                return thinking.post(self, body)
            if self.path == '/api/find':
                q = urllib.request.Request(f'http://127.0.0.1:{LIBRARY_PORT}/find', json.dumps({'need': str(body['need'])[:300]}).encode(), {'Content-Type': 'application/json'})
                try:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=60) as r: return self.reply(200, json.load(r))
                except OSError: return self.reply(502, {'error': '知识库没有回应'})
            if self.path == '/api/pick':  # 「有没有用」里人自己挑的，一组一条
                with LOCK:
                    if body['pick'] not in ('with', 'without') or not any((r['with'], r['without']) == (body['with'], body['without']) for r in library()['page']['pairs']['rows']): raise ValueError
                    picks = load(PICKS, {}); picks[f"{body['with']}-{body['without']}"] = body['pick']; save(PICKS, picks)
                return self.reply(200, {'ok': True})
            key = body['id']
            with LOCK:
                pictures = load(PICTURES, []); picture = next(p for p in pictures if p['id'] == key)
                if self.path == '/api/mark':
                    if body['mark'] not in ('keep', 'drop', None): raise ValueError
                    marks = load(MARKS, {}); marks.pop(key, None)
                    if body['mark']: marks[key] = body['mark']
                    save(MARKS, marks)
                elif self.path == '/api/tag':
                    if body['value'] not in allowed(load(ROOT / 'taxonomy.json', {}))[body['axis']] | {'other', 'unsure'}: raise ValueError
                    picture['tags'][body['axis']] = body['value']; picture['edited'] = True; save(PICTURES, pictures)
                else: return self.reply(404, {'error': '没有找到'})
            self.reply(200, {'ok': True})
        except (ValueError, KeyError, TypeError, RecursionError, StopIteration): self.reply(400, {'error': '内容不正确'})

if __name__ == '__main__':
    print(f'http://{HOST}:{PORT}', flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
