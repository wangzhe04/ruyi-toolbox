# counts the vertical lines the generator draws on each page, by regenerating it with a counting canvas
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,json,random,tempfile
from pathlib import Path
sys.dont_write_bytecode=True; sys.path.insert(0,sys.argv[1]); import generate_corpus as G
from reportlab.pdfgen import canvas
n={"v":0,"h":0}; real=canvas.Canvas.line; realr=canvas.Canvas.rect
def line(self,x1,y1,x2,y2,*a,**k): n["v" if abs(x1-x2)<.01 else "h"]+=1; return real(self,x1,y1,x2,y2,*a,**k)
def rect(self,*a,**k):
    if k.get("stroke",1): n["v"]+=2; n["h"]+=2
    return realr(self,*a,**k)
canvas.Canvas.line=line; canvas.Canvas.rect=rect
fonts=[Path("C:/Windows/Fonts/"+f) for f in ("simhei.ttf","simsun.ttc","msyh.ttc","simkai.ttf","Deng.ttf")]
from reportlab.pdfbase import pdfmetrics; from reportlab.pdfbase.ttfonts import TTFont
for i,f in enumerate(fonts): pdfmetrics.registerFont(TTFont(f"CorpusFont{i}",str(f),**({"subfontIndex":0} if f.suffix==".ttc" else {})))
S={"final-standard-cell":("corpus-v2","",7),"fresh-cell":("corpus-fresh","-fresh1",5)}
from benchmark import normalize
tab={}
for name,(corp,series,top) in S.items():
    d={p["id"]:p for p in json.load(open(EVAL+f"tb33/mineru/{name}.json",encoding="utf-8"))["pages"]}
    for c in ("scan","skew","merged_table","mixed"):
        for i in range(1,11):
            pid=f"{c}-{i:02d}"
            if pid not in d: continue
            n.update(v=0,h=0); rng=random.Random(f"ruyi-d0-v{G.GENERATOR_VERSION}{series}/{pid}"); page=G.Page(f"CorpusFont{rng.randrange(5)}"); G.LAYOUTS[c](page,rng,i)
            g=json.load(open(EVAL+f"tb33/fx/{corp}/{pid}.gold.json",encoding="utf-8")); cells=[x for x in g["blocks"] if x.get("cell")]
            if not cells: continue
            assert [b["text"] for b in page.blocks]==[b["text"] for b in g["blocks"]] if hasattr(page,"blocks") else True
            h={b["goldId"]:b for b in d[pid]["blocks"]}; ok=all(x["id"] in h and normalize(h[x["id"]]["text"])==normalize(x["text"]) and h[x["id"]]["cell"]==x["cell"] for x in cells)
            tab.setdefault(("with vertical lines" if n["v"] else "without vertical lines",name),[0,0]); t=tab[("with vertical lines" if n["v"] else "without vertical lines",name)]; t[0]+=ok; t[1]+=1
for k,v in sorted(tab.items()): print(k,"faultless %d of %d"%tuple(v))
