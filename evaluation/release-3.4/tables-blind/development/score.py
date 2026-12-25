"""score.py <truth.json> <tables.json | cache.pickle> [-v]: counts of gen/score.py, with a check at the cell"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, pickle, sys
from collections import Counter, defaultdict
sys.path[:0] = [EVAL+'tb33/blind-tables/gen', SRC+'/evaluation/document-parser']
import importlib.util
sp = importlib.util.spec_from_file_location('old', EVAL+'tb33/blind-tables/gen/score.py'); old = importlib.util.module_from_spec(sp); sp.loader.exec_module(old)
norm, fig, inter, area = old.norm, old.fig, old.inter, old.area
K = 200 / 25.4
def run(truth, R, verbose):
    G, reasons, right_reasons = defaultdict(Counter), Counter(), Counter()
    for p in json.load(open(truth, encoding='utf-8'))['pages']:
        if p['page'] not in R: continue
        r, g, used = R[p['page']], G[p['group']], set()
        for t in p['tables']:
            want = Counter(norm(c['text']) for c in t['cells'] if norm(c['text'])); best = (0, None)
            for i, x in enumerate(r['tables']):
                have = Counter(norm(c['text']) for c in x['cells'] if norm(c['text'])); s = sum((want & have).values()) / max(1, sum(want.values()))
                if s > best[0] and i not in used: best = (s, i)
            pre = '' if t['closed'] else 'open '
            g[pre + 'tables'] += 1
            if best[0] < 0.25:
                g[pre + 'refused'] += 1
                tb = [v * K for v in t['box']]
                if t['closed']: print('  not read', p['page'], t['name'], [(x['why'], [round(v / K) for v in x['box']]) for x in r['refused'] if inter(x['box'], tb) > .3 * area(tb)])
                continue
            used.add(best[1]); x = r['tables'][best[1]]; H = {(c['row'], c['col']): c for c in x['cells']}
            good = [x['rows'], x['cols']] == [t['rows'], t['cols']] and len(H) == len(t['cells']) and all((h := H.get((c['row'], c['col']))) and (h['rowSpan'], h['colSpan']) == (c['rowSpan'], c['colSpan']) for c in t['cells'])
            g[pre + ('grid right' if good else 'GRID WRONG')] += 1; bad = silent = marked = 0
            for c in t['cells']:
                n, h = norm(c['text']), H.get((c['row'], c['col'])); hn = norm(h['text']) if h else None
                ok = h and (h['rowSpan'], h['colSpan']) == (c['rowSpan'], c['colSpan']) and (hn == n or c['anyOrder'] and sorted(hn) == sorted(n))
                chk = bool(h and h['check']); g['cells'] += 1; g['cells right'] += bool(ok)
                if ok: marked += chk; right_reasons.update(w.split(':')[0] for w in (h['check'] if h else []))
                else:
                    bad += 1; silent += not chk; reasons.update(w.split(':')[0] for w in (h['check'] if h else []))
                    if fig(n): g['figures wrong'] += 1
                    if verbose or not chk: print('  ', 'SILENT' if not chk else 'marked', p['page'], (c['row'], c['col']), repr(c['text'][:40]), '->', repr(h and h['text'][:60]), h and h['check'], c['flags'])
            g['wrong SILENT'] += silent; g['wrong marked'] += bad - silent; g['right but marked'] += marked
        g['extra tables'] += len(r['tables']) - len(used)
    keys = sorted({k for g in G.values() for k in g}); print('%-20s' % '', *('%8s' % str(g)[:8] for g in G), '%8s' % 'all')
    for k in keys: print('%-20s' % k, *('%8d' % G[g][k] for g in G), '%8d' % sum(G[g][k] for g in G))
    a = Counter()
    for g in G.values(): a += g
    print('cells right %.2f %%, right cells marked %.1f %%' % (100 * a['cells right'] / max(1, a['cells']), 100 * a['right but marked'] / max(1, a['cells right'])))
    print('reasons at wrong cells', dict(reasons)); print('reasons at right cells', dict(right_reasons))
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[2].endswith('.pkl'):
        import tables as T
        R = {}
        for k, seen in pickle.load(open(sys.argv[2], 'rb')).items():
            for t in seen['tables']: T.judge(t)
            R[k] = T.output(seen)
    else: R = json.load(open(sys.argv[2], encoding='utf-8'))['pages']
    run(sys.argv[1], R, '-v' in sys.argv)
