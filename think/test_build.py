"""只读校验真实来源，并通过故意损坏副本检查错误处理。"""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pts, cls.items, cls.links = build.prepare()
        cls.library = build.read(build.DATA.parent / 'observe/library.json')
        cls.reserved = set(build.read(build.DATA / 'exam/holdout.json'))

    def test_reproducible(self):
        self.assertEqual(self.items, build.read(build.DATA / 'items.json'))
        self.assertEqual(self.links, build.read(build.DATA / 'links.json'))

    def test_active_knowledge_has_support(self):
        active = [i for i in self.items if i['status'] == '在用']
        self.assertEqual({i['post'] for i in active}, set(build.POSTS))
        for item in active:
            with self.subTest(item=item['id']):
                self.assertTrue(item['check'].endswith('？'))
                self.assertGreaterEqual(item['support']['subjects'], 2)
                self.assertEqual(item['support']['unverified'], 0)
                self.assertGreaterEqual(item['support']['cats'], 1)
                self.assertTrue(2 <= len(item['examples']) <= 3)
                self.assertGreaterEqual(item['support']['pics'], len(item['examples']))
                sources = item['examples'] + item['additional']
                self.assertEqual(len(sources), item['support']['pics'])
                self.assertEqual(len({e['subject'] for e in sources}), item['support']['subjects'])
                for eg in sources:
                    self.assertNotIn(eg['pic'], self.reserved)
                    self.assertEqual(eg['say'], self.library[eg['pic']]['core'])

    def test_distinct_subjects(self):
        images = [{'pic':'a'}, {'pic':'b'}]
        tags = {'a': {'subject':'杯子', 'category':'家居'}, 'b': {'subject':'杯子','category':'家居'}}
        status, stats = build.evidence(images, tags, '在用')
        self.assertEqual((status, stats['subjects'], stats['pics']), ('候选', 1, 2))
        tags['b']['subject'] = '台灯'
        self.assertEqual(build.evidence(images, tags, '在用')[0], '在用')
        self.assertEqual(build.evidence(images, tags, '停用')[0], '停用')
        self.assertEqual(build.evidence(images + [{'pic':'c'}], tags, '在用')[0], '候选')

    def test_one_source_card_one_post(self):
        seed = [i for i in self.items if i['src'] == 'seed']
        cards = build.read(build.DATA.parent / 'observe/cards.json')
        self.assertEqual(len(seed), len(cards))
        self.assertEqual(len(seed), len(set(i['id'] for i in seed)))
        originals = {'C' + c['id'][1:]: set(c['cases']) for c in cards}
        for item in seed:
            self.assertTrue({e['pic'] for e in item['examples']} <= originals[item['id']])

    def test_distinct_readers(self):
        p = {'role': 'E3', 'depends': ['P2']}
        a = {'points': [p, p]}
        b = {'points': []}
        self.assertEqual(list(build.consensus([a, b, b])), [])
        self.assertEqual(list(build.consensus([a, a, b]))[0][2], 2)
        self.assertTrue(all(1 <= p['views'] <= 3 for p in self.pts))

    def test_one_link_per_picture(self):
        point = {'pic': 'demo', 'role': 'E1', 'depends': ['P1', 'P1']}
        g = build.links(build.DATA, [point, point])
        self.assertEqual(g['E1>P1']['learn'], 1)
        self.assertEqual(g['X>E1']['learn'], 1)
        self.assertTrue(all(p['prior'] == p['labels'] + p['learn'] for p in self.links.values()))

    def test_rejects_unseen_set_in_either_input(self):
        with self.assertRaisesRegex(ValueError, '留存图'):
            build.points(build.DATA, self.library, {self.pts[0]['pic']})
        with self.assertRaisesRegex(ValueError, '留存图'):
            build.items(build.DATA, self.pts, self.library, {self.items[0]['examples'][0]['pic']})

    def test_rejects_untraceable_references(self):
        first = next(i for i in self.items if i['src'] == 'learn')
        rows = [p for p in self.pts if p['id'] != first['from'][0]]
        with self.assertRaisesRegex(ValueError, '来源缺失'):
            build.items(build.DATA, rows, self.library, self.reserved)
        rows = copy.deepcopy(self.pts)
        lookup = {p['id']: p for p in rows}
        a, b = first['from'][:2]
        lookup[b]['pic'] = lookup[a]['pic']
        with self.assertRaisesRegex(ValueError, '重复作证'):
            build.items(build.DATA, rows, self.library, self.reserved)


if __name__ == '__main__':
    unittest.main()
