# which known and new pages have a table with vertical lines: asks the generator again, not the picture (dev pages only)
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,json,random
from pathlib import Path
sys.dont_write_bytecode=True; sys.path.insert(0,SRC+"/evaluation/document-parser"); import generate_corpus as G
from reportlab.pdfbase import pdfmetrics; from reportlab.pdfbase.ttfonts import TTFont
seen=[]; real=G.Page.table
def table(self,*a,**k): seen.append(k.get("wired",True)); return real(self,*a,**k)
G.Page.table=table
fonts=[Path("C:/Windows/Fonts/"+f) for f in ("simhei.ttf","simsun.ttc","msyh.ttc","simkai.ttf","Deng.ttf")]
for i,f in enumerate(fonts): pdfmetrics.registerFont(TTFont(f"CorpusFont{i}",str(f),**({"subfontIndex":0} if f.suffix==".ttc" else {})))
out={}
for corp,series,ids in (("corpus-v2","",None),("corpus-fresh","-fresh1","fresh")):
    m=json.load(open(EVAL+f"tb33/fx/{corp}/manifest.json",encoding="utf-8"))["pages"]
    keep=[p["id"] for p in m if p["split"]=="dev"] if not ids else [p["id"] for p in json.load(open(EVAL+"tb33/mineru/fresh.json",encoding="utf-8"))["pages"]]
    res={"lined":[],"without":[],"none":[]}
    for pid in keep:
        seen.clear(); c,i=pid.rsplit("-",1); rng=random.Random(f"ruyi-d0-v{G.GENERATOR_VERSION}{series}/{pid}"); page=G.Page(f"CorpusFont{rng.randrange(5)}"); G.LAYOUTS[c](page,rng,int(i))
        g=json.load(open(EVAL+f"tb33/fx/{corp}/{pid}.gold.json",encoding="utf-8")); assert [b["text"] for b in page.blocks]==[b["text"] for b in g["blocks"]],pid
        assert len(seen)<=1; res["none" if not seen else "lined" if seen[0] else "without"].append(pid)
    out[corp]=res; print(corp,{k:len(v) for k,v in res.items()})
json.dump(out,open(EVAL+"tb33/scan/lined.json","w"))
