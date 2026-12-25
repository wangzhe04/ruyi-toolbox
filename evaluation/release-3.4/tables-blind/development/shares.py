"""border shares against the truth"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, time
sys.path.insert(0, SRC+'/evaluation/document-parser')
from pathlib import Path
import numpy as np
from PIL import Image
import tables as T
folder, truth, text = sys.argv[1:4]; only = sys.argv[4] if len(sys.argv) > 4 else ''
truth = {p['page']: p for p in json.load(open(truth, encoding='utf-8'))['pages']}; text = json.load(open(text, encoding='utf-8'))['pages']
hist = {True: np.zeros(21, int), False: np.zeros(21, int)}
for key, page in text.items():
    if only not in key: continue
    t0 = time.time()
    found, refused = T.look(Image.open(Path(folder) / (key + '.png')), page)
    gold = truth[key]['tables']; note = []
    for t in found:
        g = next((g for g in gold if (g['rows'], g['cols']) == (t['rows'], t['cols'])), None)
        if not g: note.append(('SIZE', t['rows'], t['cols'], [round(v / T.MM) for v in t['box']])); continue
        cell = {(r, c): i for i, q in enumerate(g['cells']) for r in range(q['row'], q['row'] + q['rowSpan']) for c in range(q['col'], q['col'] + q['colSpan'])}
        for kind, m in (('h', t['across']), ('v', t['down'])):
            for r, row in enumerate(m):
                for c, s in enumerate(row):
                    a, b = ((r - 1, c), (r, c)) if kind == 'h' else ((r, c - 1), (r, c))
                    line = cell.get(a) != cell.get(b); hist[line][int(s * 20)] += 1
                    if line and s < .75 or not line and s > .1: note.append((kind, r, c, line, round(s, 2)))
        note.append('ok %dx%d' % (t['rows'], t['cols']))
    print(key, 'tilt', page['tilt'], round(T.look.angle, 2), [(g['rows'], g['cols'], g['closed']) for g in gold], note, 'REFUSED', [(r['why'], [round(v / T.MM) for v in r['box']]) for r in refused], '%.1fs' % (time.time() - t0), flush=True)
print('line', hist[True]); print('none', hist[False])
