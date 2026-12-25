import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys, os, json; sys.path.insert(0, os.path.dirname(__file__)); sys.argv = ['x', 'nothing']
src = open(os.path.join(os.path.dirname(__file__), 'probes.py'), encoding='utf-8').read(); src = src[:src.index("which = sys.argv")]
exec(src); OUTD = EVAL+'tb33/blind-tables/probes2/images'
for n, c, t in (('navy', (40, 62, 110), (255, 255, 255)), ('g120', (120, 120, 120), (255, 255, 255)), ('g170', (170, 170, 170), None), ('g200', (200, 200, 200), None), ('g225', (225, 225, 225), None)):
    p = page(f'H-header-{n}', f'header shaded {c}, dark lines everywhere'); std(p, shade=c, hcolor=t); put(p.render())
p = page('H-header-white-lines', 'navy header, white upright lines in the header'); X, Y = std(p, shade=(40, 62, 110), hcolor=(255, 255, 255))
for x in X[1:-1]: p.ld.rectangle([(x - .1) * S, (Y[0] + .3) * S, (x + .1) * S, (Y[1] - .1) * S], fill='white'); p.bd.rectangle([(x - .1) * S, (Y[0] + .3) * S, (x + .1) * S, (Y[1] - .1) * S], fill='white')
put(p.render())
p = page('H-total-dark', 'last row and one row in the middle shaded dark'); X, Y = std(p, opt={(10, '*'): dict(shade=(90, 90, 90), color=(255, 255, 255)), (5, '*'): dict(shade=(150, 150, 150))}); put(p.render())
p = page('H-invoice-figures', 'items without lines between them: several figures in one cell'); p.table('main', 20, 40, [50, 30, 30, 30, 30], [8, 40, 8], [['货物名称', '数量', '单价', '金额', '税额'], ['液压泵\n法兰盘\n抗磨液压油', '4\n36\n5', '1280.00\n45.50\n612.40', '5120.00\n1638.00\n3062.00', '665.60\n212.94\n398.06'], ['合计', '', '', '9820.00', '1276.60']], al='lrrrr', hdr=1); put(p.render())
json.dump(dict(pages=truth), open(EVAL+'tb33/blind-tables/probes2/truth.json', 'w', encoding='utf-8'), ensure_ascii=False); json.dump({'dpi': 200, 'pages': len(truth)}, open(EVAL+'tb33/blind-tables/probes2/images/render.json', 'w'))
