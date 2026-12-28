"""从对比结果里取两种给法，做成盲选题。python observe/test/pairs.py <轮次名> <对照文件:给法> <待验证文件:给法> [分几份]
分几份时轮次名后面加 -1、-2…，每份交给一位评判；计分时把几份的名字一起写上。给法可以来自几个文件，用逗号隔开。"""
import json, sys; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; import judge
def load(s): return {r['id']: r for one in s.split(',') for f, k in [one.rsplit(':', 1)] for r in json.loads((judge.OUT / 'runs' / f).read_text()) if r['kind'] == k and r['file']}
if __name__ == '__main__':
    a, b = load(sys.argv[2]), load(sys.argv[3]); ids = [i for i in a if i in b and a[i]['file'] != b[i]['file']];  # 两边是同一张图的不用比
    parts = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    for p in range(parts):
        name = sys.argv[1] + (f'-{p + 1}' if parts > 1 else ''); mine = ids[p * len(ids) // parts:(p + 1) * len(ids) // parts]
        print(judge.build(name, [{'id': f'{i:02d}', 'need': a[i]['need'], 'a': a[i]['file'], 'b': b[i]['file']} for i in mine]), len(mine), '题')
        (judge.OUT / 'judge-keys/from').mkdir(exist_ok=True); (judge.OUT / 'judge-keys/from' / f'{name}.json').write_text(json.dumps(sys.argv[2:4]))
