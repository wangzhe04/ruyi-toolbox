"""Cell faults with and without a mark, and marks on cells that are right."""
import sys, json; sys.path.insert(0, 'gen'); import io, contextlib
from collections import Counter
import score
def go(truth, res):
    with contextlib.redirect_stdout(io.StringIO()): score.main(truth, res, 'work/tmp.json')
    S = json.load(open('work/tmp.json', encoding='utf-8')); R = json.load(open(res, encoding='utf-8'))['pages']; T = {p['page']: p for p in json.load(open(truth, encoding='utf-8'))['pages']}
    n = Counter(); marks = Counter(); left = []; alarms = Counter(); st = Counter()
    for r in S:
        if r['state'] == 'extra': st['extra'] += 1; continue
        st[('closed ' if r['closed'] else 'open ') + r['state']] += 1
        if r['state'] != 'read': continue
        if r['got'] == r['size']: st['size right'] += 1
        x = [t for t in R[r['page']]['tables'] if [t['rows'], t['cols']] == r['got']]; mine = {score.norm(c['text']) for c in next(t for t in T[r['page']]['tables'] if t['name'] == r['table'])['cells']}
        t = max(x, key=lambda t: sum(score.norm(c['text']) in mine for c in t['cells'])); H = {(c['row'], c['col']): c for c in t['cells']}; B = {tuple(b['at'][:2]): b for b in r['bad']}
        for (a, c), h in H.items():
            b = B.pop((a, c), None); w = h.get('why', [])
            if b: n['wrong, marked' if w or t['doubt'] else 'wrong, SILENT'] += 1; marks.update(w); (None if w or t['doubt'] else left.append((r['page'], b['want'], b['got'])))
            else: n['right, marked' if w else 'right, clean'] += 1; alarms.update(w)
        for k, b in B.items(): n['lost cell' + (', marked' if any(c.get('why') for c in H.values()) or t['doubt'] else ', SILENT')] += 1
    return st, n, marks, alarms, left
if __name__ == '__main__':
    for f in sys.argv[2:]:
        st, n, m, al, left = go(sys.argv[1], f); print('==', f, '\n tables', dict(st), '\n cells', dict(n), '\n marks on wrong cells', dict(m), '\n marks on right cells', dict(al), '\n still silent', left[:45])
