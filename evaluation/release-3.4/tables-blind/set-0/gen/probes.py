"""Made AFTER reading table_lines.py: aimed at weak points, and refused pages with one disturbance taken away. Not part of the blind figures."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys, os, copy
sys.path.insert(0, os.path.dirname(__file__))
import draw, clean, scan, strong
from draw import *
OUTD = EVAL+'tb33/blind-tables/probes/images'; truth = []; N = None
F['arial'] = 'C:/Windows/Fonts/arial.ttf'
def put(p, grey=False):
    truth.append(p.save(OUTD, grey=grey)); print(p.pid, len(p.tables), flush=True)
def std(p, x=20, y=40, rows=10, seed=1, name='std', h=8.5, cols=(14, 40, 22, 26, 28, 40), **k):
    r = random.Random(seed); d = [['序号', '名称', '数量', '单价', '金额', '备注']]
    for i in range(rows): q = r.randint(2, 90); u = r.choice([3.5, 12.8, 26.4, 45, 118.6]); d.append([str(i + 1), r.choice(['钢板', '螺栓', '轴承', '皮带轮', '电缆', '开关', '阀门']) + r.choice('甲乙丙丁'), str(q), f'{u:.2f}', f'{q * u:,.2f}', r.choice(['', '急用', '已到货', '分批交付'])])
    kw = dict(al='clrrrl', hdr=1); kw.update(k); return p.table(name, x, y, list(cols), [h] * (rows + 1), d, **kw)
def page(pid, note, seed=1): return Page(pid, 'probe', note, seed)
# ---- 1. ablations
def ablate(fn, pid, note, **off):
    saved = {}
    for m in off:
        saved[m] = getattr(Page, m)
        if off[m] is None: setattr(Page, m, lambda self, *a, **k: self)
        else: setattr(Page, m, off[m])
    try:
        res = fn(); p = res[0]; p.pid, p.group, p.note = pid, 'ablation', note; put(p, **res[1])
    finally:
        for m, f in saved.items(): setattr(Page, m, f)
real = Page.render
flatr = lambda self, **k: real(self, tilt=k.get('tilt', 0.0), bg=k.get('bg', (255, 255, 255)))
nokink = lambda self, **k: real(self, **{**k, 'kinks': ()})
def ablations():
    ablate(clean.c03, 'A-C03-no-stamp', 'invoice without the stamp', stamp=None)
    ablate(clean.c10, 'A-C10-no-stamp', 'delivery note without stamp', stamp=None)
    ablate(scan.s05, 'A-S05-no-stamp', 'inspection without stamp', stamp=None)
    ablate(scan.s05, 'A-S05-no-holes', 'inspection without holes', holes=None)
    ablate(scan.s07, 'A-S07-no-edges', 'sign-in sheet without dark edges', edges=None)
    ablate(scan.s02, 'A-S02-no-wear', 'goods issue with whole lines', broken=None)
    ablate(strong.p01, 'A-P01-flat', 'receiving, no perspective', render=flatr)
    ablate(strong.p02, 'A-P02-flat', 'requisition, no bend', render=flatr)
    ablate(strong.p03, 'A-P03-no-crease', 'acceptance, no fold', crease=None, render=nokink)
    ablate(strong.p05, 'A-P05-flat', 'checklist, no bend or perspective', render=flatr)
    ablate(strong.p06, 'A-P06-no-streak', 'costs, no streaks', streak=None)
    ablate(strong.p07, 'A-P07-flat', 'approval, no perspective, stamps kept', render=flatr)
    ablate(strong.p07, 'A-P07-no-stamp', 'approval, perspective kept, no stamps', stamp=None, boxstamp=None, sign=None)
    ablate(strong.p10, 'A-P10-flat', 'shift report, no bend', render=flatr)
# ---- 2. sweeps
def sweeps():
    for t in (0.05, 0.15, 0.25, 0.35, 0.55, 1.05, 1.55, 2.05, 2.95, 3.5): p = page(f'B-tilt-{t:.2f}', 'tilt only'); std(p); put(p.render(tilt=t))
    for b in (0.3, 0.6, 0.9, 1.2, 1.6, 2.2): p = page(f'B-bend-{b:.1f}', f'page bent by {b} mm'); std(p); put(p.render(bend=b))
    for k in (0.5, 1, 1.5, 2, 3, 5): p = page(f'B-keystone-{k:.1f}', f'upper corners {k} mm in'); std(p); put(p.render(quad=[(k, 0), (210 - k, 0), (210, 297), (0, 297)]))
    for k in (0.5, 1, 1.5, 2, 3): p = page(f'B-lean-{k:.1f}', f'right side {k} mm shorter at each end'); std(p); put(p.render(quad=[(0, 0), (210, k), (210, 297 - k), (0, 297)]))
# ---- 3. one feature each
def features():
    p = page('F-gap-under', 'pairs one under the other, gaps 0.6 1.0 1.4 2.0 3.0 mm'); y = 15
    for i, g in enumerate((0.6, 1.0, 1.4, 2.0, 3.0)):
        X, Y = std(p, y=y, rows=2, seed=i, name=f'upper {g}', h=7); std(p, y=Y[-1] + g, rows=2, seed=i + 20, name=f'lower {g}', h=7); y = Y[-1] + g + 21 + 9
    put(p.render())
    p = page('F-gap-beside', 'pairs side by side, gaps 0.6 1.0 1.4 2.0 3.0 mm')
    for i, g in enumerate((0.6, 1.0, 1.4, 2.0, 3.0)):
        for s, x in (('left', 20), ('right', 20 + 84 + g)): r = random.Random(i * 2 + (s == 'left')); p.table(f'{s} {g}', x, 15 + 50 * i, [20, 34, 30], [8] * 4, [['编号', '名称', '金额']] + [[f'K{r.randint(100, 999)}', '样品' + '甲乙丙'[j], f'{r.uniform(10, 999):.2f}'] for j in range(3)], al='clr', hdr=1)
    put(p.render())
    for g in (0.8, 1.1, 1.4, 1.8):
        p = page(f'F-double-border-{g}', f'double outer border {g} mm apart'); X, Y = std(p); p.rect(X[0] - g, Y[0] - g, X[-1] + g, Y[-1] + g, 0.15); put(p.render())
    p = page('F-double-inner', 'double line under the header and before the last column, 1.4 mm apart'); X, Y = std(p); p.rule(X[0], Y[1] + 1.4, X[-1], Y[1] + 1.4, 0.15); put(p.render())
    for g in (150, 180, 200, 215, 225, 235):
        p = page(f'F-pale-rows-{g}', f'inner level lines grey {g}, upright ones dark'); L = p.ld
        X, Y = std(p); L.rectangle([X[0] * S - 5, Y[0] * S - 5, X[-1] * S + 5, Y[-1] * S + 5], fill='white')
        for yy in Y[1:-1]: p.rule(X[0], yy, X[-1], yy, 0.18, (g, g, g))
        for xx in X[1:-1]: p.rule(xx, Y[0], xx, Y[-1], 0.18)
        p.rect(X[0], Y[0], X[-1], Y[-1], 0.45); put(p.render().noise(3))
    for share, tag in ((1.0, 'whole'), (0.85, '85'), (0.6, '60'), (0.4, '40')):
        p = page(f'F-worn-{tag}', f'one piece of a level line worn away over {tag} of its length between two crossing lines, and one upright piece'); X, Y = std(p)
        a, b = X[4], X[5]; m = (a + b) / 2; w = (b - a) * share / 2; p.ld.rectangle([(m - w + .15) * S, (Y[4] - .6) * S, (m + w - .15) * S, (Y[4] + .6) * S], fill='white')
        a, b = Y[7], Y[8]; m = (a + b) / 2; w = (b - a) * share / 2; p.ld.rectangle([(X[3] - .6) * S, (m - w + .15) * S, (X[3] + .6) * S, (m + w - .15) * S], fill='white'); put(p.render())
    p = page('F-worn-row', 'one level line worn away over its whole length'); X, Y = std(p); p.ld.rectangle([(X[0] + .4) * S, (Y[5] - .6) * S, (X[-1] - .4) * S, (Y[5] + .6) * S], fill='white'); put(p.render())
    for u in (1.0, 0.9, 0.7, 0.5):
        p = page(f'F-blank-line-{u}', f'signature blanks inside cells, {u} of the width of the cell'); X, Y = p.table('sign', 20, 40, [30, 60, 30, 50], [10, 26, 26, 10], [['部门', '设备科', '日期', '2026-05-06'], ['经办人\n意见', '同意', '部门\n意见', '同意'], ['主管\n意见', '同意', '财务\n意见', '同意'], ['金额', '3,480.00', '编号', '0715']], al='clcl')
        for i in (1, 2):
            for j in (1, 3): w = X[j + 1] - X[j]; m = (X[j] + X[j + 1]) / 2; p.rule(m - w * u / 2, Y[i + 1] - 6, m + w * u / 2, Y[i + 1] - 6, 0.15)
        put(p.render())
    for i, (dx, dy, w, h) in enumerate(((3, 3, 24, 11), (-4, 2, 24, 14), (4, -3, 34, 22), (-14, -4, 30, 18))):
        p = page(f'F-box-stamp-{i}', 'rectangular stamp over cells'); X, Y = std(p); x0, y0 = X[4] + dx, Y[5] + dy; c = (200, 40, 50)
        p.od.rectangle([x0 * S, y0 * S, (x0 + w) * S, (y0 + h) * S], outline=c, width=int(0.7 * S)); p.od.text(((x0 + w / 2) * S, (y0 + h / 2) * S), '现金付讫', font=font('hei', 13), fill=c, anchor='mm'); p.stamps.append(dict(kind='stamp', box=[x0, y0, x0 + w, y0 + h], text='现金付讫')); put(p.render())
    p = page('F-pen-down', 'blank rows struck out by one upright stroke'); X, Y = p.table('main', 20, 40, [14, 60, 30, 30, 36], [9] * 9, [['序号', '名称', '数量', '单价', '金额'], ['1', '灭火器', '6', '85.00', '510.00'], ['2', '水带', '4', '120.00', '480.00']] + [[''] * 5 for _ in range(5)] + [['合计', '', '10', '', '990.00']], al='clrrr', hdr=1); p.rule(64, Y[3] + .4, 63.4, Y[8] - .4, 0.35, (30, 40, 120), layer='over'); p.stamps.append(dict(kind='pen', box=[63, Y[3], 65, Y[8]], text='')); put(p.render())
    p = page('F-pen-row', 'one row struck out by a ruler line'); X, Y = std(p); p.rule(X[0] + 1, Y[5] + 4.2, X[-1] - 1, Y[5] + 4.3, 0.35, (30, 40, 120), layer='over'); p.stamps.append(dict(kind='pen', box=[X[0], Y[5] + 4, X[-1], Y[5] + 5], text='')); put(p.render())
    p = page('F-strike-cell', 'two figures struck out and corrected by hand above'); X, Y = std(p)
    for i in (3, 6): p.rule(X[4] + .3, Y[i] + 4.6, X[5] - .3, Y[i] + 4.5, 0.3, (30, 40, 120), layer='over'); p.stamps.append(dict(kind='pen', box=[X[4], Y[i] + 4, X[5], Y[i] + 5], text=''))
    put(p.render())
def spill():
    for f in ('song', 'yahei', 'deng', 'arial'):
        for pad in (0.6, 1.2):
            p = page(f'G-close-{f}-{pad}', f'figures at the right of a cell, text at the left of the next, {pad} mm from the line, {f}'); r = random.Random(7); d = [['单号', '金额', '用途', '税额', '收款人']]
            for i in range(24): v = r.choice([r.uniform(10, 999), r.uniform(1000, 99999), r.uniform(100000, 999999)]); d.append([f'{r.randint(1111, 9999)}', f'{v:,.2f}', r.choice(['第二期款', '定金', '1号楼', '30%尾款', '2026年房租', '11月水电']), f'{v * .06:,.2f}', r.choice(['甲公司', '乙厂', '丙商行'])])
            p.table('main', 20, 30, [20, 32, 40, 30, 40], [8] * 25, d, al='crlrl', hdr=1, f='song', opt={('*', c): dict(f=f if f != 'arial' or c in (1, 3, 0) else 'song') for c in range(5)}, pad=pad); put(p.render())
which = sys.argv[1:] or ['ablations', 'sweeps', 'features', 'spill']
for w in which: globals()[w]()
json.dump(dict(pages=truth), open(EVAL+'tb33/blind-tables/probes/truth.json', 'w', encoding='utf-8'), ensure_ascii=False)
