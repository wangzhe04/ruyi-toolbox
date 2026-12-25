"""Own scorer. Usage: score.py truth.json tables.json [--json out]"""
import json, sys, re, unicodedata
from collections import Counter
from difflib import SequenceMatcher
K = 200 / 25.4
def norm(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'\s|[_□☐☑☒]', '', s)
    for a, b in {'√': '✓', '×': 'x', 'X': 'x', '，': ',', '：': ':', '；': ';', '（': '(', '）': ')', '￥': '¥', '—': '-', '–': '-', '－': '-', '一一': '--', '〇': '○', '、': ',', '·': '.', '•': '.', '。': '.'}.items(): s = s.replace(a, b)
    return re.sub('-+', '-', s)
fig = lambda s: bool(re.fullmatch(r'[\d.,+\-%¥]*\d[\d.,+\-%¥]*', s))
def inter(a, b): return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
def area(a): return max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
def main(truth, res, jout=None):
    T = json.load(open(truth, encoding='utf-8'))['pages']; R = json.load(open(res, encoding='utf-8'))['pages']
    out = []; G = {}
    for p in T:
        r = R[p['page']]; used = set(); g = G.setdefault(p['group'], Counter())
        for t in p['tables']:
            want = Counter(norm(c['text']) for c in t['cells'] if norm(c['text'])); tb = [v * K for v in t['box']]; best = (0, None)
            for i, x in enumerate(r['tables']):
                have = Counter(norm(c['text']) for c in x['cells'] if norm(c['text'])); s = sum((want & have).values()) / max(1, sum(want.values()))
                if s > best[0] and i not in used: best = (s, i)
            row = dict(page=p['page'], group=p['group'], table=t['name'], closed=t['closed'], kind=t['kind'], size=[t['rows'], t['cols']], cells=len(t['cells']))
            nf = sum(fig(norm(c['text'])) for c in t['cells']); row['figures'] = nf
            g['closed' if t['closed'] else 'open'] += 1
            if t['closed']: g['cells'] += len(t['cells']); g['figs'] += nf
            if best[0] < 0.25:
                row['state'] = 'refused'; row['why'] = [(x['why'], [round(v / K) for v in x['box']]) for x in r['refused'] if inter(x['box'], tb) > 0.3 * area(tb)]
                if not row['why']: row['state'] = 'not seen'
                g[('closed ' if t['closed'] else 'open ') + row['state']] += 1; out.append(row); continue
            used.add(best[1]); x = r['tables'][best[1]]
            row.update(state='read', got=[x['rows'], x['cols']], doubt=x['doubt'], outside=x.get('outside'), across=x.get('across'))
            row['grid ok'] = row['got'] == row['size']
            d = bool(x['doubt']); pre = 'closed ' if t['closed'] else 'open '
            g[pre + 'read'] += 1; g[pre + 'read, size right'] += row['grid ok']; g[pre + 'read, doubt'] += d
            H = {(c['row'], c['col']): c for c in x['cells']}; right = fr = 0; bad = []
            texts = [(norm(c['text']), c) for c in t['cells']]
            stamp = [[v * K for v in s['box']] for s in p['over']]
            for n, c in texts:
                h = H.get((c['row'], c['col'])); sp = h and (h['rowSpan'], h['colSpan']) == (c['rowSpan'], c['colSpan']); hn = norm(h['text']) if h else None
                same = h and (hn == n or (c['anyOrder'] and sorted(hn) == sorted(n)))
                if sp and same: right += 1; fr += fig(n); continue
                if not h or not sp: k = 'place'
                else:
                    k = 'text'
                    if hn and n and SequenceMatcher(None, hn, n).ratio() < 0.34 and hn in [m for m, _ in texts]: k = 'place'
                    elif hn and not n and hn in [m for m, _ in texts if len(m) > 1]: k = 'place'
                    elif n and hn and len(hn) > len(n) + 1 and any(len(m) > 1 and m != n and m in hn.replace(n, '', 1) for m, _ in texts): k = 'place'
                us = any(inter(b, [v * K for v in c['box']]) > 0 for b in stamp)
                bad.append(dict(check=(h or {}).get('check') or '', at=[c['row'], c['col'], c['rowSpan'], c['colSpan']], want=c['text'], got=h and h['text'], gotspan=h and [h['rowSpan'], h['colSpan']], fault=k, figure=fig(n), flags=c['flags'], under_stamp=us))
            extra = [c for c in x['cells'] if (c['row'], c['col']) not in {(q['row'], q['col']) for _, q in texts}]
            row.update(right=right, figures_right=fr, bad=bad, extra_cells=len(extra)); out.append(row)
            if t['closed']:
                g['right'] += right; g['figs right'] += fr; g['cells in read'] += len(texts); g['figs in read'] += nf
                key = 'doubted ' if d else 'SILENT '
                g[key + 'place'] += sum(b['fault'] == 'place' for b in bad); g[key + 'text'] += sum(b['fault'] == 'text' for b in bad); g[key + 'figure wrong'] += sum(b['figure'] for b in bad)
                g['~ wrong cells'] += len(bad); g['~ wrong cells WITHOUT any warning'] += sum(not b['check'] and not d for b in bad); g['~ wrong FIGURES without any warning'] += sum(b['figure'] and not b['check'] and not d for b in bad)
                g['~ wrong cells, own mark missing'] += sum(not b['check'] for b in bad); g['~ right cells with a mark'] += sum(bool(c.get('check')) for c in x['cells']) - sum(bool(b['check']) for b in bad); g['~ tables all right'] += not bad and row['grid ok']; g['~ tables with a wrong grid'] += not row['grid ok']
        for i, x in enumerate(r['tables']):
            if i not in used:
                g['extra tables'] += 1; out.append(dict(page=p['page'], group=p['group'], table='(extra)', state='extra', got=[x['rows'], x['cols']], doubt=x['doubt'], box=[round(v / K) for v in x['box']], texts=[c['text'][:30] for c in x['cells'] if c['text']][:12]))
    for o in out:
        b = o.get('bad', [])
        print(f"{o['page']:24}{o['table']:11}{'closed' if o.get('closed') else 'open  ' if 'closed' in o else '      '} {str(o.get('size','')):9}{o['state']:9}", (f"{o['got']} {o['right']}/{o['cells']} figs {o['figures_right']}/{o['figures']} place {sum(q['fault']=='place' for q in b)} text {sum(q['fault']=='text' for q in b)} doubt={o['doubt']} out={o['outside']} across={o['across']}" if o['state'] == 'read' else o.get('why') or (o.get('box'), o.get('got'), o.get('texts'))))
        for q in b[:int(SHOW)]: print('      ', q['at'], repr(q['want']), '->', repr(q['got']), q['gotspan'], q['fault'], 'MARKED' if q['check'] else 'SILENT', 'FIG' if q['figure'] else '', q['flags'], 'under stamp' if q['under_stamp'] else '')
    keys = []
    for g in G.values(): keys += [k for k in g if k not in keys]
    print('\n%-28s' % '', *('%8s' % g for g in G), '%8s' % 'all')
    for k in sorted(keys): print('%-28s' % k, *('%8d' % G[g][k] for g in G), '%8d' % sum(G[g][k] for g in G))
    if jout: json.dump(out, open(jout, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
SHOW = 60
if __name__ == '__main__':
    a = sys.argv[1:]; j = None
    if '--json' in a: i = a.index('--json'); j = a[i + 1]; del a[i:i + 2]
    main(a[0], a[1], j)
