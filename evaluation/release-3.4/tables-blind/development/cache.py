"""grids and both readings of a folder, once: cache.py <images> <text.json> <out.pickle> [part of the name]"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, os, pickle, sys, time
sys.path[:0] = [SRC+'/evaluation/document-parser', SRC+'/scan-text']
from pathlib import Path
from PIL import Image
import tables as T
from ruyi_scan_text import see
folder, text, out = sys.argv[1:4]; only = sys.argv[4] if len(sys.argv) > 4 else ''
eyes, store = see.make(), {}
for key, page in json.load(open(text, encoding='utf-8'))['pages'].items():
    if only not in key: continue
    t0 = time.time(); seen = T.look(Image.open(Path(folder) / (key + '.png')), page); t1 = time.time()
    T.place(seen, page); T.twice(seen, page, eyes.spell_all); t2 = time.time()
    for t in seen['tables']:
        for c in t['cells']:
            if len(c['first']) <= 6:
                l, u, r, b = (int(v) for v in c['box']); m = int(.7 * T.MM)
                c['crop'] = seen['dark'][u + m:b - m, l + m:r - m].astype('uint8'); c['colour'] = seen['image'].crop((l + m, u + m, r - m, b - m))
    del seen['dark'], seen['image']; seen['bent'] = seen.pop('flat').low is not None; store[key] = seen
    print(key, 'bent' if seen['bent'] else '', [(t['rows'], t['cols']) for t in seen['tables']], [(r['why'], [round(v / T.MM) for v in r['box']]) for r in seen['refused']], 'grid %.1f read %.1f' % (t1 - t0, t2 - t1), flush=True)
pickle.dump(store, open(out, 'wb'))
