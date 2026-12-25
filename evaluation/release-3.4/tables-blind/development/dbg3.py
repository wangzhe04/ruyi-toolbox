import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import tables as T
f, text, key = sys.argv[1:4]
page = json.load(open(text, encoding='utf-8'))['pages'][key]
w0 = T.Way.share; fs = T.fields; mm = T.MM
cp = T.close_pairs
def spy(places, *a):
    r = cp(places, *a); print('places', [round(p/mm,1) for p in places], '->', [round(p/mm,1) for p in r[0]], r[1]); return r
T.close_pairs = spy
def share(self, p, a, b):
    s = w0(self, p, a, b)
    if s > .02 and s < .98: print('   share at', round(p/mm,1), round(a/mm,1), round(b/mm,1), round(s,2), end=';')
    return s
T.Way.share = share
seen = T.look(Image.open(f + '/' + key + '.png'), page)
print(seen['angle'], seen['flat'].low is not None, [(t['rows'], t['cols']) for t in seen['tables']], [(r['why'], [round(v/mm) for v in r['box']]) for r in seen['refused']])
