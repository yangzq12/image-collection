"""本地向量：Qwen3-Embedding-0.6B，CPU 运行，不花 API 的钱。每句话算过一次就存进 data/observe/cache/vec-embed.pt，以后直接用。"""
import hashlib, os, threading, torch; from pathlib import Path
ROOT = Path(__file__).parent.parent; HERE = ROOT / 'data/models/embed'; STORE = ROOT / 'data/observe/cache/vec-embed.pt'
torch.set_num_threads(32); _m = None; _kept = None; ONE = threading.Lock()  # 几个线程同时来问时排队算

def load():
    global _m
    if _m is None:
        from transformers import AutoModel, AutoTokenizer
        _m = (AutoTokenizer.from_pretrained(HERE, padding_side='left'), AutoModel.from_pretrained(HERE, dtype=torch.float32).eval())
    return _m
def stored(): return torch.load(STORE, weights_only=True) if STORE.exists() else {}
def vec(texts, query=None):
    with ONE: return _vec(texts, query)
def _vec(texts, query):
    """query：查询一侧要说明任务；被查的一侧不加。返回已归一化的向量。"""
    global _kept
    if _kept is None: _kept = stored()
    xs = [f'Instruct: {query}\nQuery:{x}' if query else x for x in texts]; ks = [hashlib.sha256(x.encode()).hexdigest()[:20] for x in xs]
    todo = sorted({k: x for k, x in zip(ks, xs) if k not in _kept}.items(), key=lambda a: len(a[1])); new = {}
    if todo:
        t, model = load()
        for i in range(0, len(todo), 16):
            g = todo[i:i + 16]; b = t([x for _, x in g], padding=True, truncation=True, max_length=512, return_tensors='pt')
            with torch.no_grad(): h = torch.nn.functional.normalize(model(**b).last_hidden_state[:, -1].float(), dim=1)
            new.update({k: v.clone() for (k, _), v in zip(g, h)})
        _kept = {**stored(), **_kept, **new}; STORE.parent.mkdir(parents=True, exist_ok=True); p = STORE.with_suffix(f'.{os.getpid()}.part'); torch.save(_kept, p); p.replace(STORE)  # 先读一遍再写，免得盖掉别的进程刚存的
    return torch.stack([_kept[k] for k in ks])
