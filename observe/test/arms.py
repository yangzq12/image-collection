"""同一批需求，几种给法各出一套图。python observe/test/arms.py <需求文件> <给法,给法> [序号]
none 直接写提示词；think 先想 4 个画面再挑一个，是对照：和用库的写法完全一样，只是手里没有库；lib 再加上知识库现在的回答。
序号不同就重写、重画一套；序号相同，没改过的部分直接用上次的，不再花钱。"""
import sys, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; from steps import *

def run(needs, kinds, n=0):
    lib = Library(*(json.loads((OUT / f).read_text()) for f in NOW)) if 'lib' in kinds else None
    def one(j):
        x, k = j; refs = plain(lib.answer(x['need'])) if k == 'lib' else None; refs = refs if refs and refs['办法'] else None  # 知识库说不用绕弯的，和不用库完全一样，连图都是同一张
        w = make(x['need'], x['ratio'], refs, 'make' if k == 'none' else 'think-refs' if refs else 'think', n)
        return {'id': x['id'], 'need': x['need'], 'kind': k, 'ways': [c['name'] for c in refs['办法']] if refs else [], **w, 'ratio': x['ratio'], 'file': str(paint(w['prompt'], x['ratio'], n) or '')}
    return [r for r in each(one, [(x, k) for x in needs for k in kinds], 40) if r]

if __name__ == '__main__':
    needs = json.loads((OUT / sys.argv[1]).read_text()); kinds = sys.argv[2].split(','); n = int(sys.argv[3]) if len(sys.argv) > 3 else 0; t, b = time.time(), m.spent()
    rows = run(needs, kinds, n); f = OUT / 'runs' / f"arms-{Path(sys.argv[1]).stem}-{'_'.join(kinds)}-{n}.json"; f.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f.name, len(rows), '/', len(needs) * len(kinds), round(time.time() - t), '秒 ¥%.3f 累计 ¥%.2f' % (m.spent() - b, m.spent())); print('没画出：', [(r['id'], r['kind']) for r in rows if not r['file']])
