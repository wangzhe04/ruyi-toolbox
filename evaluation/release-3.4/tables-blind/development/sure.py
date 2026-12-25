"""confidence of cells where both readings agree: right and wrong; and what the second reading does when they differ"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, pickle, sys
from collections import Counter
sys.path[:0] = [EVAL+'tables/work', SRC+'/evaluation/document-parser']
import score as S, tables as T
sys.stdout.reconfigure(encoding='utf-8')
B = EVAL+'tb33/blind-tables/'; rules = Counter(); right = []; wrong = []; left = Counter()
for truth, pkl in ((B + 'truth.json', 'images.pkl'), (B + 'probes/truth.json', 'pF.pkl'), (B + 'probes/truth.json', 'pB.pkl'), (B + 'probes2/truth.json', 'probes2.pkl')):
    try: R = pickle.load(open(EVAL+'tables/work/' + pkl, 'rb'))
    except Exception: continue
    for p in json.load(open(truth, encoding='utf-8'))['pages']:
        if p['page'] not in R or p['page'].startswith('F-gap'): continue
        for t in p['tables']:
            for x in R[p['page']]['tables']:
                H = {(c['row'], c['col'], c['rowSpan'], c['colSpan']): c for c in x['cells']}
                pairs = [(c['text'], H.get((c['row'], c['col'], c['rowSpan'], c['colSpan']))) for c in t['cells']]
                if (x['rows'], x['cols']) != (t['rows'], t['cols']) or any(h is None for _, h in pairs): continue
                if sum(S.norm(w) == S.norm(h['first']) for w, h in pairs) < .5 * len(pairs): continue
                for w, h in pairs:
                    w, a, b = S.norm(w), S.norm(h['first']), S.norm(h['second'])
                    if h['left'] > .25: left[(a == w, h['left'] > .4, bool(a))] += 1
                    if T.plain(h['first']) == T.plain(h['second']):
                        (right if a == w else wrong).append((round(h['sure'], 3), w, a, p['page']))
                    else:
                        rules[('across' if h['across'] else 'empty' if not a else 'other', 'fig' if S.fig(w) else 'text', 'both wrong' if a != w != b else 'second right' if b == w else 'first right')] += 1
print('agree, wrong:', sorted(wrong)); print('agree, right', len(right), 'below .8 .85 .9 .93 .95:', [sum(s < q for s, *_ in right) for q in (.8, .85, .9, .93, .95)])
for k, n in sorted(rules.items()): print(k, n)
print('ink left (right?, >.4, has text)', dict(left))
