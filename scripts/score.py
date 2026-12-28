"""给图片打审美分（只写分数，不删图）：
  python scripts/score.py <来源> [并行份数=5]    结果 library/<来源>-score.jsonl，可中断续跑
模型 aesthetics-predictor v2（CLIP ViT-L/14 + 线性头），权重在 data/models/aes2。
整张图补白成正方形再缩放，不裁边，免得海报两侧的字被裁掉。"""
import json, subprocess, sys, time
from pathlib import Path
import torch
from PIL import Image
from safetensors.torch import load_file
from torch.utils.data import DataLoader, Dataset
from transformers import CLIPVisionConfig, CLIPVisionModelWithProjection
ROOT = Path(__file__).resolve().parent.parent; LIB, DIR = ROOT / 'library', ROOT / 'data/models/aes2'
MEAN, STD = (torch.tensor(v).view(3, 1, 1) for v in ([.48145466, .4578275, .40821073], [.26862954, .26130258, .27577711]))
class Pictures(Dataset):
    def __init__(self, source, ids): self.source, self.ids = source, ids
    def __len__(self): return len(self.ids)
    def __getitem__(self, i):
        key = self.ids[i]
        try:
            im = Image.open(LIB / self.source / key[:2] / f'{key}.jpg').convert('RGB'); im.thumbnail((224, 224), Image.BICUBIC)
            page = Image.new('RGB', (224, 224), 'white'); page.paste(im, ((224 - im.width) // 2, (224 - im.height) // 2))
        except Exception: return key, torch.zeros(3, 224, 224), False
        x = torch.frombuffer(bytearray(page.tobytes()), dtype=torch.uint8).view(224, 224, 3).permute(2, 0, 1).float() / 255
        return key, (x - MEAN) / STD, True
def model():
    raw = json.loads((DIR / 'config.json').read_text()); keys = 'hidden_size intermediate_size projection_dim num_hidden_layers num_attention_heads num_channels image_size patch_size hidden_act layer_norm_eps'.split()
    net = CLIPVisionModelWithProjection(CLIPVisionConfig(**{k: raw[k] for k in keys}))
    N = torch.nn; head = N.Sequential(N.Linear(768, 1024), N.Dropout(.2), N.Linear(1024, 128), N.Dropout(.2), N.Linear(128, 64), N.Dropout(.1), N.Linear(64, 16), N.Linear(16, 1))
    w = load_file(DIR / 'model.safetensors'); head.load_state_dict({k[7:]: v for k, v in w.items() if k.startswith('layers.')})
    miss, extra = net.load_state_dict({k: v for k, v in w.items() if not k.startswith('layers.')}, strict=False)
    if [k for k in miss if 'position_ids' not in k] or [k for k in extra if 'position_ids' not in k]: raise SystemExit(f'权重对不上：缺 {miss[:3]} 多 {extra[:3]}')
    return net.eval(), head.eval()
def main():
    source, parts = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5
    if len(sys.argv) < 4:
        work = [subprocess.Popen([sys.executable, '-W', 'ignore', __file__, source, str(parts), str(i)]) for i in range(parts)]
        sys.exit(max(abs(p.wait()) for p in work))
    mine = int(sys.argv[3]); torch.set_num_threads(12)
    # 京东边下边打分：以下载记录为准
    book = ROOT / 'data/jd-got.jsonl' if source == 'jd' else LIB / f'{source}.jsonl'
    ids = [x['id'] for x in (json.loads(l) for l in book.open() if l.endswith('\n')) if x.get('id')]; ids = list(dict.fromkeys(ids)); out = LIB / f'{source}-score.jsonl'
    done = {json.loads(l)['id'] for l in out.open()} if out.exists() else set()
    ids = [i for i in ids if int(i[:8], 16) % parts == mine and i not in done]; net, head = model(); begin = tick = time.time(); n = 0
    with out.open('a') as f, torch.inference_mode():
        for keys, x, good in DataLoader(Pictures(source, ids), batch_size=64, num_workers=3):
            with torch.autocast('cpu', torch.bfloat16): e = net(pixel_values=x).image_embeds
            e = e.float(); s = head(e / e.norm(dim=-1, keepdim=True)).squeeze(-1)
            f.write(''.join(json.dumps({'id': k, 'aesthetic': round(v, 3) if g else None}) + '\n' for k, v, g in zip(keys, s.tolist(), good.tolist())))
            f.flush(); n += len(keys)
            if time.time() - tick > 120: tick = time.time(); print(f'{n}/{len(ids)}，{n / (tick - begin):.0f} 张/秒', flush=True)
    print('打分完成', n, f'张，{n / max(time.time() - begin, .1):.0f} 张/秒', flush=True)
if __name__ == '__main__': main()
