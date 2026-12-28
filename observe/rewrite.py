"""用某一版要求把一批图片重写一遍，写过的不再花钱。python observe/rewrite.py <要求> <已有记录文件，只取图片编号> <结果文件> [并行数]"""
import sys, time; from pathlib import Path; sys.path.insert(0, str(Path(__file__).parent)); from steps import *
if __name__ == '__main__':
    rules, src, out = sys.argv[1:4]; ids = list(json.loads((OUT / src).read_text())); t, b = time.time(), m.spent(); done = [0]
    def one(p):
        r = write(p, rules); done[0] += 1
        if done[0] % 100 == 0: print(done[0], '/', len(ids), round(time.time() - t), '秒 累计 ¥%.2f' % m.spent(), flush=True)
        return r
    R = {p: r for p, r in zip(ids, each(one, ids, int(sys.argv[4]) if len(sys.argv) > 4 else 24)) if r}; (OUT / out).write_text(json.dumps(R, ensure_ascii=False, indent=1))
    print('写好', len(R), '/', len(ids), round(time.time() - t), '秒 ¥%.2f 累计 ¥%.2f' % (m.spent() - b, m.spent()), '没写成：', [p for p in ids if p not in R])
