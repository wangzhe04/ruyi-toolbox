"""Blind table pages: drawing and damage. All measures in mm; drawn at 400 dpi, given out at 200."""
import math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

DPI = 400; S = DPI / 25.4; OUT = 200
W, H = 210.0, 297.0
PW, PH = int(round(W * S)), int(round(H * S))
OW, OH = 1654, 2339
F = {k: 'C:/Windows/Fonts/' + v for k, v in dict(song='simsun.ttc', hei='simhei.ttf', kai='simkai.ttf', yahei='msyh.ttc',
     deng='Deng.ttf', xing='STXINGKA.TTF', fang='simfang.ttf').items()}
_fc = {}
def font(name, pt):
    k = (name, round(pt * 4))
    if k not in _fc: _fc[k] = ImageFont.truetype(F[name], max(6, int(round(pt / 72 * DPI))))
    return _fc[k]

class Page:
    def __init__(self, pid, group, note, seed):
        self.pid, self.group, self.note = pid, group, note
        self.rnd = random.Random(seed); self.np = np.random.default_rng(seed)
        self.base = Image.new('RGB', (PW, PH), 'white'); self.bd = ImageDraw.Draw(self.base)
        self.lines = Image.new('RGB', (PW, PH), 'white'); self.ld = ImageDraw.Draw(self.lines)
        self.over = Image.new('RGB', (PW, PH), 'white'); self.od = ImageDraw.Draw(self.over)
        self.tables = []; self.stamps = []; self.damage = []
    # -- text
    def text(self, x, y, s, pt=10.5, f='song', color=(20, 20, 20), anchor='lt'):
        for i, line in enumerate(s.split('\n')):
            self.bd.text((x * S, (y + i * pt * 0.3528 * 1.35) * S), line, font=font(f, pt), fill=color, anchor=anchor)
    def title(self, y, s, pt=18, f='hei', x=W / 2): self.text(x, y, s, pt, f, anchor='mt')
    def rule(self, x1, y1, x2, y2, w=0.18, color=(20, 20, 20), dot=None, layer='lines'):
        d = self.ld if layer == 'lines' else self.od
        wpx = max(1, int(round(w * S)))
        if not dot:
            d.line((x1 * S, y1 * S, x2 * S, y2 * S), fill=color, width=wpx); return
        on, off = dot; L = math.hypot(x2 - x1, y2 - y1); t = 0.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        while t < L:
            e = min(L, t + on)
            d.line(((x1 + ux * t) * S, (y1 + uy * t) * S, (x1 + ux * e) * S, (y1 + uy * e) * S), fill=color, width=wpx)
            t += on + off
    def rect(self, x1, y1, x2, y2, w=0.18, color=(20, 20, 20)):
        h = w / 2
        self.rule(x1 - h, y1, x2 + h, y1, w, color); self.rule(x1 - h, y2, x2 + h, y2, w, color)
        self.rule(x1, y1 - h, x1, y2 + h, w, color); self.rule(x2, y1 - h, x2, y2 + h, w, color)
    # -- table
    def table(self, name, x, y, cols, rows, data, spans=None, opt=None, al=None, hdr=0, outer=0.45, inner=0.15,
              color=(20, 20, 20), pt=10, f='song', hf='hei', shade=None, hcolor=None, left=True, right=True, vert=True,
              horiz=True, dot=None, vdot=None, double=False, closed=True, kind='lined', hstyle=None, vstyle=None, pad=1.0):
        spans = spans or {}; opt = opt or {}; hstyle = hstyle or {}; vstyle = vstyle or {}
        nr, nc = len(rows), len(cols)
        assert len(data) == nr, (self.pid, name, len(data), nr)
        X = [x]; Y = [y]
        for c in cols: X.append(X[-1] + c)
        for r in rows: Y.append(Y[-1] + r)
        own = [[None] * nc for _ in range(nr)]; cells = []
        for r in range(nr):
            assert len(data[r]) == nc, (self.pid, name, 'row', r, len(data[r]), nc)
            for c in range(nc):
                t = data[r][c]
                if t is None: continue
                rs, cs = spans.get((r, c), (1, 1))
                for i in range(r, r + rs):
                    for j in range(c, c + cs):
                        assert own[i][j] is None and ((i, j) == (r, c) or data[i][j] is None), (self.pid, name, i, j)
                        own[i][j] = (r, c)
                o = dict(opt.get((r, '*'), {})); o.update(opt.get(('*', c), {}) if r >= hdr else {}); o.update(opt.get((r, c), {}))
                cells.append((r, c, rs, cs, t, o))
        assert all(own[i][j] for i in range(nr) for j in range(nc)), (self.pid, name, [(i, j) for i in range(nr) for j in range(nc) if not own[i][j]])
        truth = []
        for r, c, rs, cs, t, o in cells:
            bx = (X[c], Y[r], X[c + cs], Y[r + rs])
            head = r < hdr
            sh = o.get('shade') or (shade if head else None)
            if sh: self.bd.rectangle([v * S for v in bx], fill=sh)
            col = o.get('color') or (hcolor if head and hcolor else (20, 20, 20))
            ff = o.get('f') or (hf if head else f)
            a = o.get('a') or ('c' if head or not al else al[c])
            p = o.get('pt') or pt
            if t: self.cell(bx, t, p, ff, a, o, col, pad)
            if o.get('diag') == '/': self.rule(bx[0], bx[3], bx[2], bx[1], 0.15, color)
            if o.get('diag') == '\\': self.rule(bx[0], bx[1], bx[2], bx[3], 0.15, color)
            fl = [k for k in ('diag', 'touch', 'v') if o.get(k)]
            truth.append(dict(row=r, col=c, rowSpan=rs, colSpan=cs, text=t, box=[round(v, 2) for v in bx], flags=fl,
                              anyOrder=bool(o.get('any'))))
        # lines
        for j in range(nc + 1):
            edge = j in (0, nc)
            if edge and not (left if j == 0 else right): continue
            if not edge and not vert: continue
            w, d = (outer, None) if edge else vstyle.get(j, (inner, vdot or dot))
            i = 0
            while i < nr:
                if edge or own[i][j - 1] != own[i][j]:
                    k = i
                    while k < nr and (edge or own[k][j - 1] != own[k][j]): k += 1
                    self.rule(X[j], Y[i] - (outer / 2 if i == 0 else 0), X[j], Y[k] + (outer / 2 if k == nr else 0), w, color, d); i = k
                else: i += 1
        for i in range(nr + 1):
            edge = i in (0, nr)
            if not edge and not horiz: continue
            w, d = (outer, None) if edge else hstyle.get(i, (inner, dot))
            j = 0
            while j < nc:
                if edge or own[i - 1][j] != own[i][j]:
                    k = j
                    while k < nc and (edge or own[i - 1][k] != own[i][k]): k += 1
                    self.rule(X[j] - (outer / 2 if j == 0 else 0), Y[i], X[k] + (outer / 2 if k == nc else 0), Y[i], w, color, d); j = k
                else: j += 1
        if double:
            g = 0.9; self.rect(X[0] - g, Y[0] - g, X[-1] + g, Y[-1] + g, 0.15 if outer > 0.3 else 0.35, color)
        self.tables.append(dict(name=name, rows=nr, cols=nc, closed=closed, kind=kind, box=[X[0], Y[0], X[-1], Y[-1]], cells=truth))
        return X, Y
    def cell(self, bx, t, pt, f, a, o, col, pad):
        x0, y0, x1, y1 = bx
        if o.get('split'):
            u, l = t.split('\n'); ft = font(f, pt)
            self.bd.text(((x1 - 1.0) * S, (y0 + 3.6) * S), u, font=ft, fill=col, anchor='rm'); self.bd.text(((x0 + 1.5) * S, (y1 - 3.6) * S), l, font=ft, fill=col, anchor='lm'); return
        if o.get('v'): t = '\n'.join(t)
        ls = t.split('\n')
        lh = 1.15 if o.get('v') else o.get('lh', 1.3)
        want = pt
        while True:
            ft = font(f, pt); wmax = max(ft.getlength(l) for l in ls) / S; h = len(ls) * pt * 0.3528 * lh
            if (wmax <= x1 - x0 - 2 * min(pad, (x1 - x0) * 0.08) and h <= y1 - y0 - 0.3) or pt <= 5 or o.get('over'): break
            pt -= 0.25
        if pt < 6.5: print('small text', self.pid, repr(t), pt)
        elif pt < want - 1.5: print('shrunk', self.pid, repr(t), want, '->', pt)
        va = o.get('va', 'm')
        ty = {'m': (y0 + y1 - h) / 2, 't': y0 + 1.0, 'b': y1 - h - 0.6}[va]
        if o.get('touch') == 'b': ty = y1 - h + pt * 0.3528 * (lh - 1) / 2 + 0.35
        if o.get('touch') == 't': ty = y0 - pt * 0.3528 * (lh - 1) / 2 - 0.25
        for i, l in enumerate(ls):
            yy = ty + (i + 0.5) * pt * 0.3528 * lh
            if a == 'c': xx, an = (x0 + x1) / 2, 'mm'
            elif a == 'r': xx, an = x1 - pad, 'rm'
            else: xx, an = x0 + pad, 'lm'
            if o.get('touch') == 'l': xx, an = x0 - 0.15, 'lm'
            if o.get('touch') == 'r': xx, an = x1 + 0.2, 'rm'
            self.bd.text((xx * S, yy * S), l, font=ft, fill=col, anchor=an)
    # -- things over the page
    def stamp(self, cx, cy, ring, mid='', r=19, color=(214, 40, 48), rot=0):
        d = self.od; w = int(1.0 * S)
        d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], outline=color, width=w)
        pts = []
        for k in range(10):
            rr = 5.2 if k % 2 == 0 else 2.0; an = math.radians(-90 + 36 * k + rot)
            pts.append(((cx + rr * math.cos(an)) * S, (cy + rr * math.sin(an)) * S))
        d.polygon(pts, fill=color)
        n = len(ring); span = 230
        for i, ch in enumerate(ring):
            an = -90 - span / 2 + span * i / (n - 1) + rot
            im = Image.new('L', (int(8 * S), int(8 * S)), 0); ImageDraw.Draw(im).text((4 * S, 4 * S), ch, font=font('song', 13), fill=255, anchor='mm', stroke_width=2)
            im = im.rotate(-(an + 90), resample=Image.BICUBIC)
            px, py = cx + (r - 4) * math.cos(math.radians(an)), cy + (r - 4) * math.sin(math.radians(an))
            self.over.paste(color, (int((px - 4) * S), int((py - 4) * S)), im)
        if mid: d.text((cx * S, (cy + 10.5) * S), mid, font=font('song', 10), fill=color, anchor='mm', stroke_width=1)
        self.stamps.append(dict(kind='stamp', box=[cx - r, cy - r, cx + r, cy + r], text=ring + mid))
    def boxstamp(self, x, y, s, color=(200, 40, 50), pt=14):
        ft = font('hei', pt); w = ft.getlength(s) / S + 4; h = pt * 0.3528 + 4
        self.od.rectangle([x * S, y * S, (x + w) * S, (y + h) * S], outline=color, width=int(0.7 * S))
        self.od.text(((x + w / 2) * S, (y + h / 2) * S), s, font=ft, fill=color, anchor='mm')
        self.stamps.append(dict(kind='stamp', box=[x, y, x + w, y + h], text=s))
    def sign(self, x, y, w, h, color=(25, 30, 90), n=3):
        r = self.rnd; m = 5 * n
        p = [(x + w * i / m + r.uniform(-2.5, 2.5), y + (h / 2) * r.uniform(0.35, 1.0) * (1 if i % 2 else -1)) for i in range(m)]; pts = []
        for i in range(1, len(p) - 2):
            a, b, c, d = p[i - 1:i + 3]
            pts += [tuple(0.5 * ((2 * b[k]) + (-a[k] + c[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t + (-a[k] + 3 * b[k] - 3 * c[k] + d[k]) * t ** 3) * S for k in (0, 1)) for t in np.linspace(0, 1, 14)]
        self.od.line(pts, fill=color, width=int(0.45 * S), joint='curve')
        self.stamps.append(dict(kind='sign', box=[x - 3, y - h / 2 - 2, x + w + 3, y + h / 2 + 2], text=''))
    # -- damage on the ruling lines only
    def faint(self, k):
        a = 255 - np.asarray(self.lines, np.float32); self.lines = Image.fromarray((255 - a * k).astype(np.uint8)); self.damage.append(f'faint lines x{k}')
    def broken(self, n=60, r=(0.3, 1.2), fade=0.0, deep=0.25):
        a = 255 - np.asarray(self.lines, np.float32); ys, xs = np.nonzero(a.max(2) > 60)
        for q in self.np.integers(0, len(xs), n):
            rr = self.np.uniform(*r) * S; cx, cy = xs[q], ys[q]
            y0, y1, x0, x1 = max(0, int(cy - rr)), int(cy + rr) + 1, max(0, int(cx - rr)), int(cx + rr) + 1
            yy, xx = np.ogrid[y0:min(y1, PH), x0:min(x1, PW)]
            a[y0:y1, x0:x1][(yy - cy) ** 2 + (xx - cx) ** 2 <= rr * rr] *= 0.05
        if fade:
            g = self.np.random((14, 10)).astype(np.float32)
            m = np.asarray(Image.fromarray(g).resize((PW, PH), Image.BICUBIC))
            a *= np.where(m < fade, deep, 1.0)[:, :, None]
        self.lines = Image.fromarray((255 - a).astype(np.uint8)); self.damage.append(f'broken lines n={n} r={r} fade={fade}')
    # -- to a 200 dpi picture
    def flat(self):
        a = np.asarray(self.base, np.float32) * np.asarray(self.lines, np.float32) / 255
        o = np.asarray(self.over, np.float32)
        return a * (0.25 * 255 + 0.75 * o) / 255 if self.stamps else a
    def render(self, tilt=0.0, bend=0.0, spine=0.0, quad=None, kinks=(), bg=(255, 255, 255), blur=0.9):
        a = Image.fromarray(np.clip(self.flat(), 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur)); src = np.asarray(a, np.float32)
        yd, xd = np.mgrid[0:OH, 0:OW].astype(np.float32); xm = (xd + 0.5) * 25.4 / OUT; ym = (yd + 0.5) * 25.4 / OUT
        if quad:  # page corners in the photo (mm): tl, tr, br, bl
            srcp = [(0, 0), (W, 0), (W, H), (0, H)]; A = []; b = []
            for (u, v), (X, Y) in zip(quad, srcp):
                A += [[u, v, 1, 0, 0, 0, -X * u, -X * v], [0, 0, 0, u, v, 1, -Y * u, -Y * v]]; b += [X, Y]
            p = np.linalg.solve(np.array(A, float), np.array(b, float)); q = p[6] * xm + p[7] * ym + 1
            xm, ym = (p[0] * xm + p[1] * ym + p[2]) / q, (p[3] * xm + p[4] * ym + p[5]) / q
        if tilt:
            t = math.radians(tilt); cx, cy = W / 2, H / 2
            xm, ym = cx + (xm - cx) * math.cos(t) + (ym - cy) * math.sin(t), cy - (xm - cx) * math.sin(t) + (ym - cy) * math.cos(t)
        for (pos, ang) in kinks:  # fold across the page at y=pos: beyond it the lines run at another angle
            s = np.where(ym > pos, 1.0, 0.0); ym = ym + s * math.tan(math.radians(ang)) * (xm - W / 2)
        if bend: ym = ym + bend * np.sin(np.pi * np.clip(xm / W, 0, 1)) * (0.6 + 0.8 * ym / H)
        if spine: xm = xm + spine * np.exp(-xm / 25.0) * (xm / 25.0); ym = ym + spine * 1.2 * np.exp(-xm / 22.0) * (1 - 2 * ym / H)
        fx = xm * S - 0.5; fy = ym * S - 0.5; out = np.empty((OH, OW, 3), np.float32)
        inside = (fx >= 0) & (fy >= 0) & (fx < PW - 1) & (fy < PH - 1)
        ix = np.clip(fx.astype(np.int32), 0, PW - 2); iy = np.clip(fy.astype(np.int32), 0, PH - 2)
        wx = (fx - ix)[..., None]; wy = (fy - iy)[..., None]
        out = (src[iy, ix] * (1 - wx) + src[iy, ix + 1] * wx) * (1 - wy) + (src[iy + 1, ix] * (1 - wx) + src[iy + 1, ix + 1] * wx) * wy
        out[~inside] = bg
        self.a = out; self.inside = inside
        for k, v in dict(tilt=tilt, bend=bend, spine=spine, photo=bool(quad), kinks=list(kinks)).items():
            if v: self.damage.append(f'{k}={v}')
        return self
    # -- damage on the picture
    def field(self, gy, gx, lo, hi):
        g = self.np.uniform(lo, hi, (gy, gx)).astype(np.float32); return np.asarray(Image.fromarray(g).resize((OW, OH), Image.BICUBIC))[..., None]
    def gaussian(self, r):
        self.a = np.asarray(Image.fromarray(np.clip(self.a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32); return self
    def shading(self, lo=0.75, hi=1.0, g=(4, 3)): self.a = self.a * np.clip(self.field(*g, lo, hi), 0, 1.02); self.damage.append(f'shading {lo}-{hi}'); return self
    def noise(self, sd=8): self.a = self.a + self.np.normal(0, sd, (OH, OW, 1)).astype(np.float32); self.damage.append(f'noise {sd}'); return self
    def paper(self, tint=(248, 246, 240)): self.a = self.a * np.array(tint, np.float32) / 255; return self
    def specks(self, n=300, big=2.2, dark=True):
        for _ in range(n):
            y, x, r = self.np.integers(3, OH - 4), self.np.integers(3, OW - 4), self.np.uniform(0.5, big)
            R = int(r) + 1; yy, xx = np.ogrid[-R:R + 1, -R:R + 1]; m = yy * yy + xx * xx <= r * r
            sl = self.a[max(0, y - R):y + R + 1, max(0, x - R):x + R + 1]
            sl[m[:sl.shape[0], :sl.shape[1]]] = self.np.uniform(20, 110) if dark else 250
        self.damage.append(f'specks {n}'); return self
    def edges(self, l=5, t=3, r=0, b=2):
        yy, xx = np.mgrid[0:OH, 0:OW]; px = OUT / 25.4; j = self.np.normal(0, 1.2, OH).cumsum() * 0.25; k = self.np.normal(0, 1.2, OW).cumsum() * 0.25
        for w, dist in ((l, xx - j[:, None]), (r, OW - 1 - xx - j[:, None]), (t, yy - k[None]), (b, OH - 1 - yy - k[None])):
            if w: self.a *= np.clip((dist - w * px * 0.6) / (w * px * 0.4), 0.12, 1)[..., None]
        self.damage.append('dark edges'); return self
    def holes(self, x=12, ys=(108.5, 188.5), r=3, val=40):
        yy, xx = np.mgrid[0:OH, 0:OW]; px = OUT / 25.4
        for y in ys: self.a[(yy - y * px) ** 2 + (xx - x * px) ** 2 <= (r * px) ** 2] = val
        self.damage.append('punch holes'); return self
    def crease(self, pos, horizontal=True, depth=0.45, w=0.5, wob=0.3):
        px = OUT / 25.4; n = OW if horizontal else OH; m = OH if horizontal else OW
        c = pos * px + self.np.normal(0, 1, n).cumsum() * 0.06 * wob; d = np.arange(m)[:, None] - c[None]
        streng = np.clip(np.interp(np.arange(n), np.linspace(0, n, 12), self.np.uniform(0.35, 1.0, 12)), 0, 1)[None]
        f = 1 - depth * streng * np.exp(-(d / (w * px / 2)) ** 2) + 0.10 * np.exp(-((d - 7) / 5) ** 2) - 0.10 * (d < 0) * np.exp(d / 40)
        self.a *= (f if horizontal else f.T)[..., None]; self.damage.append(f"crease {'h' if horizontal else 'v'} at {pos}"); return self
    def streak(self, x, w=0.2, k=0.35, y0=0, y1=H):
        px = OUT / 25.4; a, b = int(x * px), max(int(x * px) + 1, int((x + w) * px)); self.a[int(y0 * px):int(y1 * px), a:b] *= k; self.damage.append(f'streak at x={x}'); return self
    def copy(self, r=1.0, gain=2.2, mid=165, sd=14):
        g = self.a.mean(2, keepdims=True); im = Image.fromarray(np.clip(g[..., 0], 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
        g = np.asarray(im, np.float32)[..., None]; g = g + self.np.normal(0, sd, g.shape).astype(np.float32)
        self.a = np.repeat(255 / (1 + np.exp(-(g - mid) * gain / 32)), 3, 2).astype(np.float32); self.damage.append(f'photocopy blur={r} gain={gain} mid={mid}'); return self
    def source(self, dpi=150):
        im = Image.fromarray(np.clip(self.a, 0, 255).astype(np.uint8)); s = im.resize((int(OW * dpi / OUT), int(OH * dpi / OUT)), Image.BOX if dpi > 199 else Image.BILINEAR)
        self.a = np.asarray(s.resize((OW, OH), Image.BICUBIC), np.float32); self.damage.append(f'{dpi} dpi source'); return self
    def jpeg(self, q=60):
        import io
        b = io.BytesIO(); Image.fromarray(np.clip(self.a, 0, 255).astype(np.uint8)).save(b, 'JPEG', quality=q); b.seek(0)
        self.a = np.asarray(Image.open(b).convert('RGB'), np.float32); self.damage.append(f'jpeg {q}'); return self
    def light(self, x, y, lo=0.55, power=1.0):
        yy, xx = np.mgrid[0:OH, 0:OW]; d = np.hypot(xx / OW - x, yy / OH - y); self.a *= np.clip(1 - (1 - lo) * (d / 1.1) ** power, lo, 1)[..., None]; self.damage.append(f'uneven light to {lo}'); return self
    def shadow(self, pts, k=0.6, soft=25):
        im = Image.new('L', (OW, OH), 255); ImageDraw.Draw(im).polygon([(u * OW, v * OH) for u, v in pts], fill=int(255 * k))
        self.a *= np.asarray(im.filter(ImageFilter.GaussianBlur(soft)), np.float32)[..., None] / 255; self.damage.append('shadow'); return self
    def save(self, folder, grey=False):
        im = Image.fromarray(np.clip(self.a, 0, 255).astype(np.uint8))
        if grey: im = im.convert('L').convert('RGB')
        im.save(f'{folder}/{self.pid}.png', dpi=(OUT, OUT))
        return dict(page=self.pid, group=self.group, note=self.note, damage=self.damage, over=self.stamps, tables=self.tables)
