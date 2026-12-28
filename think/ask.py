"""测试用的小客户端：把每一步的任务写成文件，由做题的一方照着写答案，再交回去。只走本机的 3397，不调任何接口模型。
python3 -I think/ask.py open <文件夹> <题目文件> [几条]　　开始一道题，任务写在 <文件夹>/task.md
python3 -I think/ask.py submit <文件夹>　　　　　　　　　　交 <文件夹>/answer.json，拿下一步；做完时结果在 <文件夹>/final.json"""
import json, os, sys, urllib.request
from pathlib import Path
PORT = os.environ.get('THINK_PORT', '3397')
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def call(path, body):
    q = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with OPEN.open(q, timeout=120) as r: return json.load(r)

def show(d, r):
    (d / 'session.json').write_text(json.dumps(r, ensure_ascii=False, indent=1))
    if r.get('done'):
        (d / 'final.json').write_text(json.dumps(r, ensure_ascii=False, indent=1)); (d / 'task.md').unlink(missing_ok=True)
        print(f"做完了：{len(r['ideas'])} 条思路，结果在 {d / 'final.json'}"); return
    ids = [t['id'] for t in r['tasks']]
    out = [f"# 这一步：{r['stage']}（任务 {'、'.join(ids)}）", '',
           f"把答案写成一个 JSON 对象存到 {d / 'answer.json'}，键是任务编号，值照各任务的「答案格式」写：{{{', '.join(chr(34) + i + chr(34) + ': {…}' for i in ids)}}}",
           '每个任务只按它自己的要求和输入写，不要借用别的任务里的知识。写完运行 submit。', '']
    if r.get('errors'): out += ['## 上次交的答案有问题，改了再交', *('- ' + e for e in r['errors']), '']
    for t in r['tasks']:
        out += [f"## 任务 {t['id']}", '### 要求', t['rules'], '', '### 输入', t['input'], '', '### 答案格式（JSON Schema）', '```json', json.dumps(t['schema'], ensure_ascii=False), '```', '']
    (d / 'task.md').write_text('\n'.join(out))
    print(f"下一步：{r['stage']}，任务在 {d / 'task.md'}" + ('（上次的答案有问题，见文件开头）' if r.get('errors') else ''))

if __name__ == '__main__':
    cmd, d = sys.argv[1], Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True)
    if cmd == 'open':
        topic = Path(sys.argv[3]).read_text().strip() if os.path.exists(sys.argv[3]) else sys.argv[3]
        show(d, call('/open', {'topic': topic, 'n': int(sys.argv[4]) if len(sys.argv) > 4 else 3, 'key': os.environ.get('THINK_KEY') or None}))
    else:
        s = json.loads((d / 'session.json').read_text()); a = d / 'answer.json'
        try: answers = json.loads(a.read_text())
        except Exception as e: print(f'answer.json 读不出来：{e}'); sys.exit(1)
        r = call('/submit', {'session': s['session'], 'answers': answers})
        if not r.get('errors'): a.rename(d / f"answer-{s['stage']}.json")
        show(d, r)
