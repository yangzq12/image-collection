"""把记录归到做法卡：只看文字，不再看图。十条一批，哪张卡都不是的，说出它的办法，留给人归纳成新卡。
python observe/attach.py <记录文件> <做法卡文件> <结果文件> [check 抽多少条和人工归类对照]"""
import json, random, sys, time; from pathlib import Path; sys.path.insert(0, str(Path(__file__).parent)); from steps import *
I = {'type': 'integer'}; ANS = S(rows=L(S(id=I, card=I, fit=E('就是它', '相近', '不是'), new=N), 10))
def attach(recs, cards, n=0):
    """recs：{pid: 记录}；返回 {pid: {'card': 卡的序号, 'fit': 就是它|相近|不是, 'new': 它自己的办法}}"""
    r = rule('attach'); K = '做法卡：\n' + '\n'.join(f"{i}. {c['name']}：{c['how']}" for i, c in enumerate(cards, 1)); ids = list(recs)
    def one(g):
        T_ = '记录：\n' + '\n'.join(f"{i}. 表达：{recs[p]['core']}　创意：{recs[p]['idea']}" for i, p in enumerate(g, 1))
        a = kept('attach', key(r, K, T_, n), lambda: m.ask('归类', r, [K, T_], ANS)); by = {x['id']: x for x in a['rows']}
        return {p: {'card': by[i]['card'] - 1, 'fit': by[i]['fit'], 'new': by[i]['new']} for i, p in enumerate(g, 1) if i in by and 0 < by[i]['card'] <= len(cards)}
    out = {}
    for d in each(one, [ids[i:i + 10] for i in range(0, len(ids), 10)], 24): out.update(d or {})
    return out
if __name__ == '__main__':
    R = {p: r for p, r in json.loads((OUT / sys.argv[1]).read_text()).items() if r.get('idea')}; C = json.loads((OUT / sys.argv[2]).read_text()); b, t = m.spent(), time.time()
    own = {p: {i for i, c in enumerate(C) if p in c['cases']} for p in R}
    if len(sys.argv) > 4: ps = [p for p in R if own[p]]; random.Random(9).shuffle(ps); R = {p: R[p] for p in ps[:int(sys.argv[4])]}
    A = attach(R, C); (OUT / sys.argv[3]).write_text(json.dumps(A, ensure_ascii=False, indent=1))
    print(len(A), '/', len(R), '条', round(time.time() - t), '秒 ¥%.3f 累计 ¥%.2f' % (m.spent() - b, m.spent()))
    for f in ('就是它', '相近', '不是'):
        g = [p for p in A if A[p]['fit'] == f]; print(f, len(g), f"其中和人工归类一致 {sum(A[p]['card'] in own[p] for p in g)}" if len(sys.argv) > 4 else '', '没有特别办法', sum(not A[p]['new'] for p in g) if f != '就是它' else '')
    for p in A:
        if A[p]['fit'] != '就是它' and A[p]['new']: print(' ', A[p]['fit'], C[A[p]['card']]['name'], '←', A[p]['new'], '｜', R[p]['core'][:26])
