import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,sys
sys.path.insert(0,"."); sys.dont_write_bytecode=True
from benchmark import normalize
C=EVAL+"tb33/fx/corpus-v2/"; R=EVAL+"tb33/mineru/"
al={p["id"]:p for p in json.load(open(R+"align-dev-standard-cell.json",encoding="utf-8"))["pages"]}
for pid in sys.argv[1:]:
    raw=json.load(open(R+f"runs/dev-standard/{pid}.raw.json",encoding="utf-8")); g=json.load(open(C+pid+".gold.json",encoding="utf-8")); hit={b["goldId"]:b for b in al[pid]["blocks"]}
    print("=====",pid)
    for b in raw["pages"][0]["blocks"]:
        if b["type"]=="table":
            for c in b["content"]:
                if isinstance(c["content"],str): print(c["content"].replace("</tr>","\n").replace("</td>"," |").replace("<td>","").replace("<tr>","")[:1100])
    grid={}
    for x in g["blocks"]:
        if x.get("cell"): grid.setdefault(x["cell"]["row"],{})[x["cell"]["col"]]=x["text"]+("" if x["cell"]["rowSpan"]*x["cell"]["colSpan"]==1 else "[%dx%d]"%(x["cell"]["rowSpan"],x["cell"]["colSpan"]))
    print("gold:"); [print("  ",[grid[r].get(c) for c in range(max(grid[r])+1)]) for r in sorted(grid)][:0]
