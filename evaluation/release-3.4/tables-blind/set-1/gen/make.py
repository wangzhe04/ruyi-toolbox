import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import kit, k, s, ph
B = EVAL+'tables/blind'
only = sys.argv[1:]
old = {p['page'][:3]: p for p in json.load(open(B + '/truth.json', encoding='utf-8'))['pages']} if only else {}
truth = []
for fn in k.ALL + s.ALL + ph.ALL:
    if only and fn.__name__ not in only: truth.append(old[fn.__name__.upper()]); continue
    p, kw = fn(); truth.append(p.save(B + '/images', **kw))
    print(truth[-1]['page'], [(x['rows'], x['cols'], len(x['cells']), x['closed']) for x in truth[-1]['tables']], flush=True)
json.dump(dict(note='invented content; measures in mm on the undistorted page', pages=truth), open(B + '/truth.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
ts = [t for p in truth for t in p['tables']]
fig = __import__('re').compile(r'[\d.,+\-%¥]*\d[\d.,+\-%¥]*')
print('pages', len(truth), 'closed', sum(t['closed'] for t in ts), 'open', sum(not t['closed'] for t in ts), 'cells', sum(len(t['cells']) for t in ts), 'figs', sum(bool(fig.fullmatch(c['text'].strip())) for t in ts for c in t['cells']))
print('PROBLEMS', len(kit.PROBLEMS))
for x in kit.PROBLEMS[:60]: print(' ', x)
