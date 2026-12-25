import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import clean, scan, strong
out = EVAL+'tb33/blind-tables/images'; truth = []
only = set(sys.argv[1:])
for fn in clean.ALL + scan.ALL + strong.ALL:
    if only and fn.__name__ not in only: continue
    p, kw = fn(); truth.append(p.save(out, **kw)); t = truth[-1]
    print(t['page'], [(x['name'], x['rows'], x['cols'], len(x['cells']), x['closed']) for x in t['tables']], flush=True)
if not only: json.dump(dict(note='invented content; measures in mm on the undistorted page', pages=truth), open(EVAL+'tb33/blind-tables/truth.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
