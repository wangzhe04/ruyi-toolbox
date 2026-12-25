import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, glob, os
from PIL import Image
B = EVAL+'tables/blind'
T = json.load(open(B + '/truth.json', encoding='utf-8'))['pages']
bad = []
for p in T:
    im = Image.open(f"{B}/images/{p['page']}.png"); W, H = (v * 25.4 / 200 for v in im.size)
    for t in p['tables']:
        seen = {}
        x0, y0, x1, y1 = t['box']
        for c in t['cells']:
            a, b, d, e = c['box']
            if not (0 <= a < d <= W and 0 <= b < e <= H and x0 - .01 <= a and d <= x1 + .01 and y0 - .01 <= b and e <= y1 + .01): bad.append((p['page'], 'box', c['box']))
            for i in range(c['row'], c['row'] + c['rowSpan']):
                for j in range(c['col'], c['col'] + c['colSpan']):
                    if (i, j) in seen: bad.append((p['page'], 'twice', i, j))
                    seen[i, j] = 1
        if len(seen) != t['rows'] * t['cols']: bad.append((p['page'], 'holes'))
assert len(T) == 30 == len(glob.glob(B + '/images/*.png'))
print('layout check failures', len(bad), bad[:5])
