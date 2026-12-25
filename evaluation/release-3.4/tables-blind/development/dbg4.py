import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import tables as T
f, text, key = sys.argv[1:4]
page = json.load(open(text, encoding='utf-8'))['pages'][key]
w = T.without_streaks; r = lambda n: round(n / T.MM, 1)
def spy(a, b):
    out = w(a, b); print('LINES', [tuple(map(r, l)) for l in sorted(a) if l[2] - l[1] > 80], 'DROPPED', [tuple(map(r, l)) for l in a if l not in out]); return out
T.without_streaks = spy
seen = T.look(Image.open(f + '/' + key + '.png'), page); T.place(seen, page)
print(seen['angle'], seen['flat'].low is not None, [(t['rows'], t['cols']) for t in seen['tables']], [(q['why'], [round(r(v)) for v in q['box']]) for q in seen['refused']])
