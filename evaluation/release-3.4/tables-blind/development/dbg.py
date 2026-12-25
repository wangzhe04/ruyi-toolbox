import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import tables as T
f, key = sys.argv[1:3]
page = json.load(open(sys.argv[3], encoding='utf-8'))['pages'][key]
solve = T.solve
def spy(h, v, ways, darks, whole=None):
    mm = T.MM; r = lambda n: round(n / mm, 1)
    got = solve(h, v, ways, darks, whole)
    print('GROUP', len(h), len(v), [(t['rows'], t['cols']) for t in got[0]], [q['why'] for q in got[1]])
    if len(h) + len(v) > 6:
        print('  h', [(r(y), r(a), r(b)) for y, a, b in sorted(h)][:60]); print('  v', [(r(y), r(a), r(b)) for y, a, b in sorted(v)][:60])
    return got
T.solve = spy
T.look(Image.open(f + '/' + key + '.png'), page)
