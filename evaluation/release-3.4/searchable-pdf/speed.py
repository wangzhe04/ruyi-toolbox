import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,io,time,random; sys.path[:0]=[SRC+'/scan-text']
from pathlib import Path; from PIL import Image
from ruyi_scan_text import searchable as s
random.seed(1); L=[c for c in Path(SRC+'/scan-text/ruyi_scan_text/characters.txt').read_text(encoding='utf-8').split('\n') if len(c)==1 and 0x4e00<=ord(c)<0x9fa5][:3000]
S=(1654,2339); im=Image.effect_noise((620,877),60).convert('L')
def dense(n): return {"page":n,"size":list(S),"turned":0,"tilt":0.0,"lines":[{"text":"".join(random.choices(L,k=38)),"box":[.1,.05+i*.022,.9,.066+i*.022]} for i in range(40)]}
for n in (50,300):
    src=io.BytesIO(); im.save(src,'PDF',save_all=True,append_images=[im]*(n-1)); rows=[dense(i+1) for i in range(n)]; out=Path(EVAL+'pdf/speed.pdf')
    t=time.time(); made=s.make(src,rows,out); a=time.time(); s.check(src,out,rows,made); print(n,'make %.1f s check %.1f s, %.1f KB a page more'%(a-t,time.time()-a,(out.stat().st_size-len(src.getvalue()))/n/1000))
