"""核对 library：每条记录都有对应且大小一致的文件，并随机抽看。"""
import json,random,os,collections,glob
from PIL import Image
random.seed(7); S=Image.new('RGB',(1900,1500),'white'); tot=size=0; ids=collections.Counter()
for y,n in enumerate(('chasm','pitt','cgl','pku','pexels-ads', 'pexels', 'jd')):
    R=[json.loads(l) for l in open(f'library/{n}.jsonl')]; files={os.path.basename(p)[:-4] for p in glob.glob(f'library/{n}/*/*.jpg')}
    at=lambda r: f"library/{n}/{r['id'][:2]}/{r['id']}.jpg"
    bad=[r['id'] for r in R if r['id'] not in files or os.path.getsize(at(r))!=r['bytes']]
    for r in random.sample(R,400): Image.open(at(r)).load()
    L=sorted(max(r['width'],r['height']) for r in R); print(n,len(R),'文件',len(files),'缺失或不符',len(bad),'长边中位',L[len(L)//2],'<800:',sum(x<800 for x in L)); tot+=len(R); size+=sum(r['bytes'] for r in R); ids.update(r['id'] for r in R)
    for x,r in enumerate(random.sample(R,8)):
        im=Image.open(at(r)); im.thumbnail((230,290)); S.paste(im,(x*237,y*300))
S.save('data/library-look.jpg',quality=88); print('合计',tot,f'{size/1e9:.1f} GB','跨来源相同',sum(v>1 for v in ids.values()))
