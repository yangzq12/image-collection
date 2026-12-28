"""把归好类的新记录并进库：python observe/grow.py <旧库> <做法卡> <新库> <新做法卡> <新记录>:<归类结果> …　（只重写记录、不改归类的，不写冒号后面）
只收「就是它」：「相近」的经人细读有四成站不住（「就是它」92% 站得住），会让例子和办法对不上。其余的留在库里、不进卡，等攒够同样的再归纳成新卡。"""
import json, sys; from pathlib import Path; OUT = Path(__file__).parent.parent / 'data/observe'; J = lambda f: json.loads((OUT / f).read_text())
old, cards, new, grown, *more = sys.argv[1:]; R, C = J(old), J(cards); n = 0
for a in more:
    r, _, at = a.partition(':'); R.update(J(r))
    for p, x in (J(at) if at else {}).items():
        c = C[x['card']]['cases']
        if x['fit'] == '就是它' and p not in c and not any(p in k['cases'] for k in C): c.append(p); n += 1
for f, d in ((new, R), (grown, C)): (OUT / f).write_text(json.dumps(d, ensure_ascii=False, indent=1))
print(len(R), '条记录，新归进卡', n, '条；每张卡', min(len(c['cases']) for c in C), '到', max(len(c['cases']) for c in C), '条')
