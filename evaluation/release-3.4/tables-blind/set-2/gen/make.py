import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, os, re, glob
sys.path.insert(0, os.path.dirname(__file__))
import kit, a, b
from PIL import Image
B = EVAL+'tables/blind2'
fns = [getattr(a, f'c{i:02d}') for i in range(1, 11)] + [getattr(a, f's{i:02d}') for i in range(1, 13)] + [getattr(b, f'h{i:02d}') for i in range(1, 9)]
only = sys.argv[1:]
old = {p['page'][:3]: p for p in json.load(open(B + '/truth.json', encoding='utf-8'))['pages']} if only else {}
truth = []
for fn in fns:
    if only and fn.__name__ not in only: truth.append(old[fn.__name__.upper()]); continue
    p, kw = fn(); truth.append(p.save(B + '/images', **kw))
json.dump(dict(note='invented content; measures in mm on the undistorted page', pages=truth), open(B + '/truth.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
bad = []
for p in truth:
    W, H = (v * 25.4 / 200 for v in Image.open(f"{B}/images/{p['page']}.png").size)
    for t in p['tables']:
        seen = set(); x0, y0, x1, y1 = t['box']
        for c in t['cells']:
            q, r, d, e = c['box']
            if not (0 <= q < d <= W and 0 <= r < e <= H and x0 - .01 <= q and d <= x1 + .01 and y0 - .01 <= r and e <= y1 + .01): bad.append((p['page'], 'box'))
            for i in range(c['row'], c['row'] + c['rowSpan']):
                for j in range(c['col'], c['col'] + c['colSpan']):
                    if (i, j) in seen: bad.append((p['page'], 'twice'))
                    seen.add((i, j))
        if len(seen) != t['rows'] * t['cols']: bad.append((p['page'], 'holes'))
ts = [t for p in truth for t in p['tables']]
fig = re.compile(r'[\d.,+\-%¥]*\d[\d.,+\-%¥]*')
print('pages', len(truth), len(glob.glob(B + '/images/*.png')), 'closed', sum(t['closed'] for t in ts), 'open', sum(not t['closed'] for t in ts), 'cells', sum(len(t['cells']) for t in ts), 'figs', sum(bool(fig.fullmatch(c['text'])) for t in ts for c in t['cells']))
print('layout failures', len(bad), bad[:5]); print('PROBLEMS', len(kit.PROBLEMS))
for x in kit.PROBLEMS[:40]: print(' ', x)
