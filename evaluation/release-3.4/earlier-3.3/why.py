import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,sys,re,collections
sys.path.insert(0,"."); sys.dont_write_bytecode=True
import align_candidate as A
from benchmark import *
C=EVAL+"tb33/fx/corpus-v2/"; R=EVAL+"tb33/mineru/"
man=json.load(open(C+"manifest.json",encoding="utf-8")); cat={p["id"]:p["category"] for p in man["pages"]}; sha={p["id"]:p["sha256"] for p in man["pages"]}
al={p["id"]:p for p in json.load(open(R+"align-dev-standard-cell.json",encoding="utf-8"))["pages"]}
for pid,p in al.items():   # numbers in running text that do not count as right, and places
    g=json.load(open(C+pid+".gold.json",encoding="utf-8")); hit={b["goldId"]:b for b in p["blocks"]}
    for x in g["blocks"]:
        h=hit.get(x["id"])
        for n in x.get("numbers",[]):
            if not (h and re.search(rf"(?<![\d.,]){re.escape(normalize(n))}(?![\d.,%])",normalize(h["text"]))): print("number",pid,n,"|",x["text"][:60],"|",h and h["text"][:60])
        if not (h and h["locationProposed"]): print("place",pid,repr(x["text"][:30]),x.get("cell"),"missing" if not h else "found")
def repair(cells):
    """An empty body column that the heading does not have: close the gap."""
    rows=collections.defaultdict(list)
    for c in cells: rows[c["cell"]["row"]].append(c)
    width=max(c["cell"]["col"]+c["cell"]["colSpan"] for c in cells); head=rows[0]
    if len(rows)<2: return False
    last=max(head,key=lambda c:c["cell"]["col"])
    spare=last["text"]=="" and last["cell"]["col"]==width-1 or last["cell"]["colSpan"]==2 and last["cell"]["rowSpan"]==1 and not any(c["cell"]["rowSpan"]>1 or c["cell"]["colSpan"]>1 for c in cells if c is not last)
    if not spare: return False
    for col in range(1,width-1):
        body=[c for c in cells if c["cell"]["row"]>0 and c["cell"]["col"]==col]
        if len(body)==len(rows)-1 and all(c["text"]=="" and c["cell"]["colSpan"]==1 for c in body):
            for c in cells:
                if c["cell"]["row"]>0 and c["cell"]["col"]>col: c["cell"]["col"]-=1
            for c in body: cells.remove(c)
            if last["text"]=="": cells.remove(last)
            else: last["cell"]["colSpan"]=1
            return True
    return False
real=A.mineru_blocks; fixed=[]
def patched(raw):
    b=real(raw); cells=[x for x in b if x["cell"]]
    keep=list(cells)
    if cells and repair(keep): fixed.append(1); return [x for x in b if not x["cell"] or any(x is k for k in keep)]
    return b
counts=collections.defaultdict(collections.Counter)
for pid in al:
    truth=json.load(open(C+pid+".gold.json",encoding="utf-8")); raw=json.load(open(R+f"runs/dev-standard/{pid}.raw.json",encoding="utf-8"))
    got,_,_=A.propose_page(truth,patched(raw),sha[pid],truth.get("rotation",0),True)
    counts[cat[pid]].update(score_page(truth,{"status":"succeeded","blocks":got},sha[pid],True))
print("tables repaired:",len(fixed))
for c,v in sorted(counts.items()): m=metrics(v); print(c,{k:None if m[k] is None else round(m[k],3) for k in ("cellAccuracy","numberAccuracy","sourceAccuracy","orderAccuracy")})
