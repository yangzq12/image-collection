"""把观察提炼为可重建的网络，纯文件操作，不请求模型。

python3 -IB think/build.py build    校验原始标注后，生成要点、条目、连接
python3 -IB think/build.py check    在内存重建，检查 Git 里的成品是否过时
python3 -IB think/build.py show     查看在岗情况，不写数据
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data/think'
CRE = ('D1', 'D2', 'D3', 'D4', 'D5')
ELE = ('E1', 'E2', 'E3', 'E4', 'E5')
EXP = ('P1', 'P2', 'P3', 'P4', 'P5', 'P6')
POSTS = CRE + ELE + EXP
FIELDS = ('name', 'why', 'check', 'how', 'when', 'not_when')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=1) + '\n'
    if path.exists() and path.read_text() == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     suffix='.part', delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def keyed(rows, field, source):
    out = {}
    for row in rows:
        key = row[field]
        require(key and key not in out, f'{source} 中的 {field} 为空或重复：{key}')
        out[key] = row
    return out


def consensus(readers):
    """同一看图人在同一岗位只能投一次票。保留原来的点序号以免来源引用漂移。"""
    seen = defaultdict(dict)
    for n, row in enumerate(readers):
        for point in row['points']:
            seen[point['role']].setdefault(n, point)
    for k, (post, votes) in enumerate(sorted(seen.items()), 1):
        if len(votes) < 2 or post not in POSTS:
            continue
        examples = list(votes.values())
        point = dict(examples[0])
        point['depends'] = sorted({x for p in examples for x in p.get('depends', []) if x in POSTS})
        yield k, point, len(votes)


def points(data, library, reserved):
    out, used = [], set()

    def register(pic):
        require(pic in library, f'没有原始观察记录：{pic}')
        require(pic not in reserved, f'留存图进入了学习批次：{pic}')
        require(pic not in used, f'图片跨批次重复：{pic}')
        used.add(pic)

    def add(key, pic, row, p, views):
        require(p['role'] in POSTS, f'{key} 的岗位无效')
        for field in ('what', 'why'):
            require(p.get(field, '').strip(), f'{key} 缺少 {field}')
        out.append({'id': key, 'pic': pic, 'say': library[pic]['core'],
                    'cat': row.get('cat', ''), 'lead': row.get('lead', ''),
                    **{x: p.get(x, '') for x in ('what', 'why', 'move', 'role', 'role2', 'model')},
                    'depends': sorted({x for x in p.get('depends', []) if x in POSTS}), 'views': views})

    for batch in sorted((data / 'learn').glob('b[0-9]*')):
        if not batch.is_dir():
            continue
        mapping = read(batch / 'map.json')
        rows = keyed([r for f in sorted(batch.glob('points-*.json')) for r in read(f)], 'pic', batch)
        require(set(rows) == set(mapping), f'{batch.name} 的观察记录与清单不符，缺 {len(mapping.keys()-rows.keys())}，多 {len(rows.keys()-mapping.keys())}')
        for index, row in rows.items():
            pic = mapping[index]
            register(pic)
            require(len(row['points']) <= 2, f'{index} 一张图最多留两个要点')
            for n, p in enumerate(row['points'], 1):
                require(p.get('move', '').strip(), f'{index} 缺少可迁移的做法')
                add(f'{batch.name}-{index}-{n}', pic, row, p, 1)

    seed = data / 'seed'
    mapping = read(seed / 'pics-map.json')
    readers = [keyed(read(f), 'pic', f) for f in sorted(seed.glob('teach-*.json'))]
    require(len(readers) == 3 and all(r.keys() == mapping.keys() for r in readers), '试学记录应为同一组图片的三份独立判断')
    for index, pic in mapping.items():
        register(pic)
        rows = [r[index] for r in readers]
        for k, point, views in consensus(rows):
            add(f'b0-{index}-{k}', pic, rows[0], point, views)
    return out


def links(data, pts):
    """同一张图、同一条有向连接只算一次。标注样本没有原图 ID，独立列出来源。"""
    by_pic = defaultdict(list)
    for point in pts:
        by_pic[point['pic']].append(point)
    evidence = Counter()
    for rows in by_pic.values():
        creative = {p['role'] for p in rows if p['role'] in CRE} or {'X'}
        edges = set()
        for p in rows:
            role = p['role']
            if role in ELE + EXP:
                edges.update((c, role) for c in creative)
            for dep in p['depends']:
                if role in CRE and dep in ELE + EXP or role in ELE and dep in EXP:
                    edges.add((role, dep))
                elif role in EXP and dep in ELE:
                    edges.add((dep, role))
        evidence.update(edges)

    seed = data / 'seed'
    majority = read(seed / 'majority.json')['D']
    labels = []
    for k in (2, 3):
        lines = (seed / f'labels-EP-{k}.tsv').read_text().splitlines()
        values = {key: post for key, post, *_ in (line.split('\t') for line in lines)}
        require(len(values) == len(lines), '画面标注编号重复')
        labels.append(values)
    a, b = labels
    require(a.keys() == b.keys(), '两份画面标注编号不同')
    cooccurs = set()
    for key, role in a.items():
        pic = 'I' + key[1:4]
        c = majority.get(pic)
        if role == b[key] and role in ELE + EXP and c in CRE + ('X',):
            cooccurs.add((pic, c, role))
    annotated = Counter((c, role) for _, c, role in cooccurs)
    return {f'{c}>{role}': {'prior': n, 'learn': evidence[c, role],
                            'labels': annotated[c, role],
                            'note': f'学习图 {evidence[c, role]} 次，旧标注样本 {annotated[c, role]} 次'}
            for (c, role), n in sorted((evidence + annotated).items())}

def evidence(examples, subjects, status):
    """单一主体的多张图不证明可迁移。缺标注时保持候选，原始证据不丢。"""
    seen, groups, product, missing = set(), set(), set(), 0
    for ex in examples:
        row = subjects.get(ex['pic'], {})
        subject, category = row.get('subject', '').strip(), row.get('category', '').strip()
        seen.add(ex['pic'])
        if not subject or not category:
            missing += 1
            continue
        product.add(subject)
        groups.add(category)
        ex.update(subject=subject, category=category)
    if status == '在用' and (len(product) < 2 or missing):
        status = '候选'
    support = {'pics': len(seen), 'subjects': len(product), 'cats': len(groups), 'unverified': missing}
    return status, support


def items(data, pts, library, reserved):
    """只从可追溯的案例产生上场知识。条目 ID 与顺序无关，历史反馈可以跨版本使用。"""
    out = []
    by_point = keyed(pts, 'id', '学习要点')
    subjects = read(data / 'learn/subjects.json')
    require(not reserved.intersection(subjects), '留存图不可用作已核实主体')
    require(subjects.keys() <= library.keys(), '主体标注缺少原始观察记录')
    def add(iid, spec, refs, source, examples):
        require(spec.get('post') in POSTS, f'{iid} 找不到岗位')
        for field in FIELDS:
            require(isinstance(spec.get(field), str) and spec[field].strip(), f'{iid} 缺少 {field}')
        require(examples, f'{iid} 无例证')
        pictures = {e['pic'] for e in examples}
        require(len(pictures) == len(examples), f'{iid} 同一张图重复作证')
        require(not pictures & reserved, f'{iid} 误用了留存图')
        require(all(e['pic'] in library and e['say'] and e['see'] for e in examples), f'{iid} 例子不完整')
        status = spec.get('status', '在用')
        require(status in ('在用', '候选', '停用'), f'{iid} 状态错误')
        status, support = evidence(examples, subjects, status)
        out.append({'id': iid, 'post': spec['post'], **{k: spec[k] for k in FIELDS},
                    'examples': examples[:3], 'additional': examples[3:], 'support': support,
                    'from': refs, 'src': source, 'status': status})

    seed = data / 'seed'
    raw = {}
    for f in sorted(seed.glob('cards-*.json')):
        for c in read(f):
            card = c['card']
            c = {k: v for k, v in c.items() if k not in ('votes', '待认领')}
            require(card not in raw or c == raw[card], f'做法卡多个来源不一致：{card}')
            raw[card] = c
    principles = read(seed / 'principles.json')
    require(principles.keys() == raw.keys(), '每张旧卡需要一条且仅一条归纳')
    for key, spec in sorted(principles.items()):
        row = raw[key]
        sources = keyed(row['examples'], 'pic', key)
        examples = []
        for pic in spec['examples']:
            require(pic in sources and pic in library, f'{key} 引用了错误的例子：{pic}')
            rec = library[pic]
            examples.append({'pic': pic, 'say': rec['core'], 'see': rec['idea']})
        add(key, {**row, **spec}, [key], 'seed', examples)

    for spec in read(data / 'learn/methods.json'):
        examples = []
        for key in spec['points']:
            p = by_point.get(key)
            require(p and p['role'] == spec['post'], f'{spec["id"]} 的来源缺失或不属于本岗：{key}')
            examples.append({'pic': p['pic'], 'say': p['say'], 'see': p['what']})
        add(spec['id'], spec, spec['points'], 'learn', examples)
    keyed(out, 'id', '知识条目')
    return out


def prepare(data=DATA):
    library = read(data.parent / 'observe/library.json')
    holdout = read(data / 'exam/holdout.json')
    reserved = set(holdout)
    require(len(holdout) == len(reserved) and reserved <= library.keys(), '留存图编号重复或不存在')
    posts = keyed(read(data / 'posts.json'), 'id', '岗位')
    require(set(posts) == set(POSTS), '岗位表与规则不符')
    for layer, ids in [('创意', CRE), ('元素', ELE), ('表现', EXP)]:
        require(all(posts[p]['layer'] == layer for p in ids), f'{layer}岗位归属不符')
    pts = points(data, library, reserved)
    methods = items(data, pts, library, reserved)
    graph = links(data, pts)
    return pts, methods, graph


def report(posts, methods, graph):
    active = Counter(i['post'] for i in methods if i['status'] == '在用')
    for layer in ('创意', '元素', '表现'):
        print(layer, '、'.join(f"{p['id']} {p['name']}({active[p['id']]})" for p in posts
                           if p['layer'] == layer and active[p['id']] and p.get('state') == '在岗') or '无')
    print(f'知识 {len(methods)} 条，在用 {sum(active.values())} 条，连接 {len(graph)} 条')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check', 'points', 'links', 'items', 'show'))
    action = parser.parse_args().action
    if action == 'show':
        report(read(DATA / 'posts.json'), read(DATA / 'items.json'), read(DATA / 'links.json'))
        return
    if action == 'points':
        pts = points(DATA, read(DATA.parent / 'observe/library.json'), set(read(DATA / 'exam/holdout.json')))
    else:
        pts, methods, graph = prepare()
        files = {'items': methods, 'links': graph}
        for name, value in files.items():
            path = DATA / f'{name}.json'
            if action == 'check':
                require(path.exists() and value == read(path), f'{path.name} 与来源不一致，请运行 build')
            elif action in ('build', name):
                write(path, value)
        report(read(DATA / 'posts.json'), methods, graph)
    if action in ('build', 'points'):
        write(DATA / 'learn/points.json', pts)
        for post in POSTS:
            write(DATA / f'learn/in-{post}.json', [p for p in pts if p['role'] == post])
    print(f'学习要点 {len(pts)} 个，来自 {len({p["pic"] for p in pts})} 张图')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f'构建未通过：{exc}')
