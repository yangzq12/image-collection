"""思路网络的机械部分：不调模型，用一个照格式随手填的假执行方，查选择和状态推进对不对。
.venv/bin/python -I think/test_think.py"""
import copy, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from net import Net, topic_key
from flow import Flow, run

POSTS = [dict(id=i, layer=l, name=i, job='岗', owns='管…', how='想…', state='在岗') for i, l in
         [('D1', '创意'), ('D2', '创意'), ('D3', '创意'), ('D4', '创意'), ('D5', '创意'), ('E1', '元素'), ('E2', '元素'), ('E4', '元素'), ('P1', '表现'), ('P2', '表现'), ('P4', '表现'), ('P9', '表现')]]
ITEMS = [dict(id=f'{p}-{k}', post=p, name=f'{p} 做法 {k}', why='道理', check='先问？', how='做法', when='适合', examples=[dict(say='说', see='看')]) for p in ('D1', 'D2', 'D3', 'D4', 'D5') for k in (1, 2, 3, 4)]
ITEMS += [dict(id=f'{p}-1', post=p, name=f'{p} 做法', why='道理', how='做法', examples=[]) for p in ('E1', 'E2', 'E4', 'P1', 'P2', 'P4')]  # P9 没有知识：不在岗
LINKS = {'D4>P4': {'prior': 9}, 'D4>P1': {'prior': 3}, 'D2>E1': {'prior': 9}, 'D2>P2': {'prior': 6}, 'D3>E4': {'prior': 9}, 'D1>E2': {'prior': 8}, 'D5>E2': {'prior': 5}, 'X>E4': {'prior': 5}, 'E4>P1': {'prior': 4}, 'D1>P2': {'prior': 2}}

def net(): return Net(data=dict(posts=copy.deepcopy(POSTS), items=copy.deepcopy(ITEMS), links=copy.deepcopy(LINKS), stats={}, history={}))

def fake(fit, plain=False, bad=(), needs=()):
    """假执行方：审题按给定的对口分；创意里 bad 岗位说立不住；其余照格式填。"""
    def do(tasks):
        out = {}
        for t in tasks:
            if t['id'] == 'read':
                out['read'] = dict(subject='东西', kind='电商商品图', use='主图', audience='人', message='它很静', facts=['静'], hard='图不出声', plain=plain,
                                   fit=[dict(post=p, score=fit.get(p, 0), why='理由') for p in t['schema']['properties']['fit']['items']['properties']['post']['enum']])
            elif t['id'] == 'idea':
                blocks = t['input'].split('===== 路径 ')[1:]; ideas = []
                for b in blocks:
                    no = int(b.split(' ')[0]); post = b.split('【岗位 ')[1].split(' ')[0]
                    item = b.split('〔')[1].split('〕')[0] if '〔' in b else ''
                    ideas.append(dict(path=no, ok=post not in bad, item=item, basis='适用', confirm='', truth='真相', picture=f'{post} 的画面 {item or no}', line='一句字', needs=[dict(post=n, why='要紧') for n in needs], reason='立不住' if post in bad else ''))
                out['idea'] = dict(ideas=ideas)
            else:
                posts = t['schema']['properties']['slots']['items']['properties']['post']['enum']
                out[t['id']] = dict(slots=[dict(post=p, item=f'{p}-1', basis='适用', design=f'{p} 的决定', why='因为') for p in posts])
        return out
    return do

class T(unittest.TestCase):
    def test_sparse_and_complete(self):
        f = Flow(net(), keep=False); r = run(f, '题目一', fake({'D1': 2, 'D2': 2, 'D3': 0, 'D4': 2, 'D5': 1}))
        self.assertTrue(r['done']); self.assertEqual(len(r['ideas']), 3)
        posts = [i['创意']['岗位'].split()[0] for i in r['ideas']]
        self.assertEqual(sorted(posts), ['D1', 'D2', 'D4'])  # 对口 2 分的三个上场，0 分和 1 分的不上
        for i in r['ideas']:
            self.assertTrue(1 <= len(i['元素']) <= 2); self.assertTrue(1 <= len(i['表现']) <= 2)  # 每层只上一两个
            self.assertNotIn('P9', i['表现'])  # 没有知识的岗位不上场

    def test_links_decide_lower_layers(self):
        f = Flow(net(), keep=False); r = run(f, '题目二', fake({'D2': 2, 'D3': 2, 'D4': 2}))
        by = {i['创意']['岗位'].split()[0]: i for i in r['ideas']}
        self.assertIn('E1', by['D2']['元素']); self.assertIn('E4', by['D3']['元素']); self.assertIn('P4', by['D4']['表现'])

    def test_named_needs_win(self):
        f = Flow(net(), keep=False); r = run(f, '题目三', fake({'D2': 2}, needs=['E2', 'P4']), n=1)
        self.assertIn('E2', r['ideas'][0]['元素']); self.assertIn('P4', r['ideas'][0]['表现'])

    def test_same_topic_never_repeats(self):
        f = Flow(net(), keep=False); seen = set()
        for _ in range(4):
            r = run(f, '同一道题', fake({'D1': 2, 'D2': 2, 'D4': 2}))
            pairs = {(p['post'], p['item']) for p in r['trail']}
            self.assertFalse(pairs & seen); seen |= pairs
        self.assertEqual(len(seen), 12)  # 3 个岗位 × 4 条知识全部走过，没有重复
        r = run(f, '同一道题', fake({'D1': 2, 'D2': 2, 'D4': 2}))
        self.assertEqual(r['ideas'], [])  # 走完了就不再硬出

    def test_deterministic(self):
        a = run(Flow(net(), keep=False), '题目四', fake({'D1': 2, 'D3': 1, 'D5': 2}))['trail']
        b = run(Flow(net(), keep=False), '题目四', fake({'D1': 2, 'D3': 1, 'D5': 2}))['trail']
        self.assertEqual(a, b)  # 同样的题目、历史和知识，选择相同

    def test_drop_and_zero(self):
        f = Flow(net(), keep=False); r = run(f, '题目五', fake({'D1': 2, 'D2': 2}, bad=('D1',)))
        self.assertEqual([i['创意']['岗位'].split()[0] for i in r['ideas']], ['D2', 'D2'][:len(r['ideas'])]); self.assertEqual(r['dropped'][0]['post'], 'D1')
        r = run(Flow(net(), keep=False), '题目六', fake({}))
        self.assertEqual(r['ideas'], [])  # 谁都不对口：0 条

    def test_plain(self):
        r = run(Flow(net(), keep=False), '尺码表', fake({'D2': 2}, plain=True))
        self.assertEqual(r['ideas'][0]['创意']['岗位'].split()[0], 'X'); self.assertIn('E4', r['ideas'][0]['元素'])

    def test_bad_answer_is_rejected(self):
        f = Flow(net(), keep=False); r = f.open('题目七'); r2 = f.submit(r['session'], {'read': {'subject': 'x'}})
        self.assertTrue(r2['errors']); self.assertEqual(r2['stage'], '审题')

    def test_credit_moves_choice(self):
        n = net(); f = Flow(n, keep=False)
        for _ in range(6): n.credit({'post': 'D4', 'used_items': [], '元素': [], '表现': []}, False)
        r = run(f, '题目八', fake({'D1': 2, 'D2': 2, 'D4': 2, 'D5': 2}))
        self.assertNotIn('D4', [p['post'] for p in r['trail']])  # 屡战屡败的往后排

    def test_sibling_spread(self):
        r = run(Flow(net(), keep=False), '题目九', fake({'D1': 2, 'D5': 2}), n=2)
        self.assertTrue(all(i['元素'] for i in r['ideas']))

    def test_topic_key(self):
        self.assertEqual(topic_key('破壁机， 静音。'), topic_key('破壁机静音'))

if __name__ == '__main__': unittest.main(verbosity=1)
