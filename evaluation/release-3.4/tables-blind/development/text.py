"""recognised text of a folder of pages, once. text.py <folder> <out.json>"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, time
from pathlib import Path
sys.path.insert(0, SRC+'/scan-text')
from ruyi_scan_text import see
from PIL import Image
folder, out = map(Path, sys.argv[1:3])
eyes, pages = see.make(), {}
for p in sorted(folder.glob('*.png')):
    t = time.time(); r = eyes.page(Image.open(p))
    pages[p.stem] = {"turned": r["turned"], "tilt": r["tilt"], "seconds": round(time.time() - t, 2),
        "lines": [{"text": list(l["text"]), "at": l["at"], "score": l["score"], "quad": l["quad"].tolist(), **({"stamp": True} if l.get("stamp") else {})} for l in r["lines"]]}
    print(p.stem, r["turned"], r["tilt"], len(r["lines"]), pages[p.stem]["seconds"], flush=True)
out.write_text(json.dumps({"dpi": 200, "pages": pages}, ensure_ascii=False), encoding='utf-8')
