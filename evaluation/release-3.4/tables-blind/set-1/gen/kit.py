import random, math
import numpy as np
from PIL import Image
import draw
draw.F.update({k: 'C:/Windows/Fonts/' + v for k, v in dict(stsong='STSONG.TTF', stfang='STFANGSO.TTF', stkai='STKAITI.TTF',
    zhong='STZHONGS.TTF', xihei='STXIHEI.TTF', you='SIMYOU.TTF', dengb='Dengb.ttf', msjh='msjh.ttc', li='SIMLI.TTF', shu='FZSTK.TTF',
    xinwei='STXINWEI.TTF', arial='arial.ttf', times='times.ttf', calibri='calibri.ttf', cambria='cambria.ttc', cour='cour.ttf',
    tahoma='tahoma.ttf', verdana='verdana.ttf', arialn='ARIALN.TTF', georgia='georgia.ttf', consola='consola.ttf').items()})

PROBLEMS = []

class P(draw.Page):
    def __init__(self, pid, group, note, seed, land=False):
        W, H = (297.0, 210.0) if land else (210.0, 297.0)
        draw.W, draw.H = W, H
        draw.PW, draw.PH = int(round(W * draw.S)), int(round(H * draw.S))
        draw.OW, draw.OH = (2339, 1654) if land else (1654, 2339)
        self.W, self.H = W, H
        super().__init__(pid, group, note, seed)
    def cell(self, bx, t, pt, f, a, o, col, pad):
        real = self.bd; rec = []
        class Rec:
            def text(_, xy, s, font=None, fill=None, anchor=None, **k):
                rec.append((s, real.textbbox(xy, s, font=font, anchor=anchor), font))
                real.text(xy, s, font=font, fill=fill, anchor=anchor, **k)
        self.bd = Rec()
        try: super().cell(bx, t, pt, f, a, o, col, pad)
        finally: self.bd = real
        drawn = ''.join(r[0] for r in rec)
        if drawn != t.replace('\n', ''): PROBLEMS.append((self.pid, 'text differs', t, drawn))
        S = draw.S
        for s, b, ft in rec:
            if not o.get('touch') and (b[0] < bx[0] * S - 1 or b[2] > bx[2] * S + 1 or b[1] < bx[1] * S - 1 or b[3] > bx[3] * S + 1):
                PROBLEMS.append((self.pid, 'overflow', s, [round(v / S, 1) for v in b], bx))
            if ft.size / draw.DPI * 72 < 7: PROBLEMS.append((self.pid, 'small', s, ft.size / draw.DPI * 72))
            nd = bytes(ft.getmask('\U000ffffd'))
            for ch in s:
                if not ch.isspace() and bytes(ft.getmask(ch)) in (nd, b''): PROBLEMS.append((self.pid, 'no glyph', ch, f))

def T(p, x, y, cols, rows, data, name='main', **kw):
    """data: '<' is covered from the left, '^' from above."""
    nr, nc = len(data), len(data[0])
    if isinstance(rows, (int, float)): rows = [rows] * nr
    assert len(rows) == nr and all(len(r) == nc for r in data), (p.pid, name, len(rows), nr, [len(r) for r in data], nc)
    assert len(cols) == nc, (p.pid, name, len(cols), nc)
    spans = {}; out = [[None] * nc for _ in range(nr)]
    for r in range(nr):
        for c in range(nc):
            t = data[r][c]
            if t in ('<', '^'): continue
            cs = 1
            while c + cs < nc and data[r][c + cs] == '<': cs += 1
            rs = 1
            while r + rs < nr and data[r + rs][c] == '^': rs += 1
            out[r][c] = t
            if (rs, cs) != (1, 1): spans[(r, c)] = (rs, cs)
    p.table(name, x, y, cols, rows, out, spans, **kw)
    assert p.tables[-1]['box'][2] <= p.W - 5 and p.tables[-1]['box'][3] <= p.H - 5, (p.pid, name, p.tables[-1]['box'])

def m(v, d=2): return f'{v:,.{d}f}'

def fax(p, lpi=100, thr=170, speck=250):
    g = p.a.mean(2)
    im = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8))
    OW, OH = im.size
    s = im.resize((OW, int(OH * lpi / 200)), Image.BILINEAR)
    b = np.asarray(s, np.float32) + p.np.normal(0, 14, (s.size[1], s.size[0]))
    b = Image.fromarray(np.where(b > thr, 255, 0).astype(np.uint8)).resize((OW, OH), Image.NEAREST)
    p.a = np.repeat(np.asarray(b, np.float32)[..., None], 3, 2)
    p.damage.append(f'fax {lpi} lpi threshold {thr}')
    p.specks(speck, 1.4)
    return p

def _title(self, y, s, pt=18, f='hei', x=None): self.text(self.W / 2 if x is None else x, y, s, pt, f, anchor='mt')
P.title = _title
