import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, re, unicodedata
from pathlib import Path
from PIL import Image
B = Path(EVAL+'tb33'); strict = lambda s: re.sub(r'\s+', '', ''.join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in s))
lined = json.load(open(B / 'scan/lined.json')); print({k: ({a: len(b) for a, b in v.items()} if isinstance(v, dict) else v) for k, v in lined.items()})
for tab, corpus, imgs in (('tab-sm1280', 'corpus-v2', 'img200'), ('tab-fsm1280', 'corpus-fresh', 'fresh200')):
    man = {p['id']: p for p in json.load(open(B / 'fx' / corpus / 'manifest.json', encoding='utf-8'))['pages']}
    res = json.load(open(B / 'scan' / (tab + '.json'), encoding='utf-8'))['pages']; assert all(man[k]['split'] == 'dev' for k in res)
    tot = ok = num = nok = pages = extra = 0; notread = []; bad = []; noncell = []
    for k, r in res.items():
        gold = [b for b in json.load(open(B / 'fx' / corpus / man[k]['annotation'], encoding='utf-8'))['blocks'] if b.get('cell')]
        if not gold:
            if r['tables']: extra += 1
            continue
        if not r['tables']: notread.append(k); continue
        pages += 1; t = r['tables'][0]; assert len(r['tables']) == 1
        G = {(b['cell']['row'], b['cell']['col'], b['cell']['rowSpan'], b['cell']['colSpan']): strict(b['text']) for b in gold}
        M = {(c['row'], c['col'], c['rowSpan'], c['colSpan']): strict(c['text']) for c in t['cells']}
        for g, s in G.items():
            f = bool(re.search(r'\d', s)); tot += 1; num += f
            if M.get(g) == s: ok += 1; nok += f
            else: bad.append((k, g, s, M.get(g)))
        if set(M) - set(G): noncell.append((k, len(set(M) - set(G)), [M[x] for x in set(M) - set(G)][:3]))
    print(tab, 'pages read', pages, 'cells', ok, '/', tot, 'with digits', nok, '/', num, 'tables on pages without gold cells', extra, bad, 'cells beyond gold', noncell, '\n  pages with gold cells and nothing read:', notread)
    s = Image.new('RGB', (5 * 420, ((len(notread) + 4) // 5) * 594), 'white')
    for i, k in enumerate(notread): s.paste(Image.open(B / 'scan' / imgs / (k + '.png')).convert('RGB').resize((415, 588), Image.LANCZOS), (i % 5 * 420, i // 5 * 594))
    s.save(f'work/notread-{tab}.png')
