import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,sys,collections
sys.path.insert(0,"."); from benchmark import *
R=EVAL+"tb33/mineru/"; C=EVAL+"tb33/fx/corpus-fresh/"
man=json.load(open(C+"manifest.json",encoding="utf-8")); P={p["id"]:p for p in man["pages"]}
def score_of(name):
    d=json.load(open(R+name+".json",encoding="utf-8")); k=collections.defaultdict(collections.Counter); whole=collections.defaultdict(lambda:[0,0])
    for row in d["pages"]:
        p=P[row["id"]]; t=read_json(C+p["annotation"]); k[p["category"]].update(score_page(t,row,p["sha256"],True))
        g=[x for x in t["blocks"] if x.get("cell")]; h={b["goldId"]:b for b in row["blocks"]}
        whole[p["category"]][0]+=all(x["id"] in h and normalize(h[x["id"]]["text"])==normalize(x["text"]) and h[x["id"]]["cell"]==x["cell"] for x in g); whole[p["category"]][1]+=1
    return {c:metrics(v) for c,v in k.items()},whole
if __name__=="__main__":
    for n in ("fresh","fresh-cell","fresh-cell-gap"):
        m,w=score_of(n)
        for c in m: print(n.ljust(15),c.ljust(13),{k:None if m[c][k] is None else round(m[c][k],3) for k in ("cellAccuracy","numberAccuracy","numberAccuracyCommaFixed","sourceAccuracy","orderAccuracy")},"%d/%d"%(m[c]["correctCells"],m[c]["cells"]),"tables without a fault",w[c])
