# -*- coding: utf-8 -*-
"""Rebuild the rows from files\\ only (nothing is taken from generator.py) and compare them with truth.json."""
import os, sys, re, io, csv, json, datetime as dt
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import openpyxl

HERE = os.path.abspath(sys.argv[1])   # 只读文件，不看生成器，自己把每一行重建出来，再和 truth.json 比
F = os.path.join(HERE, 'files')
rows, open_items = [], []
C2 = Decimal('0.01')


def book(n, **k):
    return openpyxl.load_workbook(os.path.join(F, n), **k)


def grid(ws):
    return [[c.value for c in r] for r in ws.iter_rows()]


def text(n, enc):
    with open(os.path.join(F, n), 'rb') as f:
        return f.read().decode(enc)


# ---- reference tables
M = {}
for r in grid(book('物料主数据.xlsx').active)[1:]:
    M[r[0]] = dict(name=r[1], unit=r[2], old=r[3])
BYNAME = {v['name']: k for k, v in M.items()}
BYOLD = {v['old']: k for k, v in M.items()}
BYINT = {int(k): k for k in M if k.isdigit()}
assert len(BYNAME) == len(BYOLD) == len(M) and len(BYINT) == sum(k.isdigit() for k in M)
S = {}
for r in grid(book('仓库对照表.xlsx').active)[1:]:
    for a in [r[0], r[1], r[3]] + re.sub('\uff08.*?\uff09', '', r[2]).split('、'):
        assert a not in S
        S[a] = r[1]


def dec(x):
    if isinstance(x, Decimal):
        return x
    if isinstance(x, (int, float)):
        return Decimal(repr(x))
    x = x.translate({0xFF10 + i: 48 + i for i in range(10)}).replace(',', '').replace('¥', '').replace('元', '').strip()
    return Decimal(x)


def add(doc, date, store, code, way, qty, amount, file, sheet='', name=None, unit=None):
    if isinstance(date, dt.datetime):
        date = date.date()
    assert date.year == 2026, (file, doc, date)
    m = M[code]
    if name is not None:
        assert name.strip() == m['name'], (file, doc, code, name)
    if unit is not None:
        assert unit == m['unit'], (file, doc, code, unit)
    amount = dec(amount)
    a = amount.quantize(C2, ROUND_HALF_UP)
    assert abs(a - amount) < Decimal('0.000001'), (file, doc, amount)   # no rounding question anywhere
    assert way in ('入库', '出库')
    rows.append((doc, date.isoformat(), store, code, m['name'], way, dec(qty).normalize(), m['unit'], a.normalize(), file, sheet))


# ---- 青浦 1-2月
n = '青浦仓1-2月出入库.xlsx'
wb = book(n, data_only=True)
for sh in ('1月', '2月'):
    for r in grid(wb[sh])[3:]:
        if not r[1] or '示例' in (r[9] or ''):
            continue
        m = re.fullmatch(r'(RK|CK)(\d\d)(\d\d)(\d\d)-\d\d', r[0])
        d = dt.date(2000 + int(m[2]), int(m[3]), int(m[4]))   # rule 2: the slip number holds the date
        if d != r[1].date():
            assert r[1].year == 2025 and (d.month, d.day) == (r[1].month, r[1].day)
        if d.year != 2026:
            continue
        assert (m[1] == 'RK') == (r[5] == '入库')
        assert r[6] > 0 or '冲红' in r[9]
        add(r[0], d, S[r[2]], r[3], r[5], r[6], r[8], n, sh, r[4], r[7])

# ---- 青浦 3月
n = '青浦仓3月出入库.xlsx'
ws = book(n)['3月']
hidden = void = 0
for r in ws.iter_rows(min_row=2):
    if not r[1].value:
        continue
    hidden += bool(ws.row_dimensions[r[0].row].hidden)
    if r[0].font.strike:
        assert all(c.font.strike for c in r if c.value is not None)
        void += 1
        continue
    v = [c.value for c in r]
    add(v[0], v[1], S[v[2]], v[3], v[5], v[6], v[8], n, '3月', v[4], v[7])
assert hidden > 5 and void == 3 and ws.auto_filter.ref

# ---- 青浦 4月
n = '青浦4月.xlsx'
wb = book(n, data_only=True)
fix = defaultdict(dict)
for r in grid(wb['更正'])[2:]:
    fix[r[0], r[1]][r[2][:4]] = (r[3], r[4])
used, seen = set(), set()
for r in grid(wb['4月'])[3:]:
    if not r[1]:
        continue
    way, q, a = ('入库', r[5], r[6]) if r[5] is not None else ('出库', r[7], r[8])
    assert (r[5] is None) != (r[7] is None)
    code, name, fx = r[2], r[3], fix.get((r[0], r[2]), {})
    for k, (was, new) in fx.items():
        used.add((r[0], r[2], k))
        if k == '数量':
            assert dec(was) == q
            q = new
        elif k == '金额':
            assert dec(was) == dec(a)
            a = new
        elif k == '物料编码':
            code, name = new, None
        else:
            assert k == '同一行录'[:4]
    if any(k.startswith('同一行') for k in fx):
        if (r[0], r[2]) in seen:
            continue
        seen.add((r[0], r[2]))
    add(r[0], r[1], S['青浦仓'[:2]], code, way, q, a, n, '4月', name, r[4])
assert len(used) == 4 and len(seen) == 1

# ---- 北仑 ledger cards
n = '北仑仓物料明细账2026上半年.xlsx'
for ws in book(n, data_only=True):
    g = grid(ws)
    head = ' '.join(str(x) for x in g[1] if x)
    code, name, unit = re.search(r'物料编码:(\S+)', head)[1], re.search(r'品名:(.+?) 单位', head)[1], re.search(r'单位:(\S+)', head)[1]
    year, month, bal = int(g[2][0][:4]), None, None
    for r in g[4:]:
        month = r[0] or month
        if r[3] == '上年结转':
            bal = dec(r[10])
        if r[1] is None:
            assert r[3] in ('上年结转', '本月合计', '本年累计', '过次页', '承前页')
            continue
        way, q, p, a = ('入库', r[4], r[5], r[6]) if r[4] is not None else ('出库', r[7], r[8], r[9])
        bal += dec(q) if way == '入库' else -dec(q)
        assert bal == dec(r[10]) and dec(q) * dec(p) == dec(a)
        assert q > 0 or r[3].startswith('冲销')
        add(r[2], dt.date(year, month, r[1]), S['北仑仓'], code, way, q, a, n, ws.title, name, unit)

# ---- 北仑 7月
n = '北仑仓7月.xlsx'
ws = book(n, data_only=True)['Sheet1']
for off, way in ((1, '入库'), (9, '出库')):
    last, i = 1, 4
    vals = []
    while ws.cell(i, off).value != '合计':
        vals.append([ws.cell(i, off + k) for k in range(7)])
        i += 1
    raw = [c[1].value for c in vals]
    got = []
    for k, x in enumerate(raw):
        m, d = ('%s' % x).split('.')
        cand = [int(d)] + ([int(d) * 10] if d in '123' and len(d) == 1 else [])
        got.append([c for c in cand])
    # every way to read the column in ascending order; there must be exactly one
    ways = [[]]
    for c in got:
        ways = [w + [x] for w in ways for x in c if not w or x >= w[-1]]
    assert len(ways) == 1, (way, ways)
    for d, c in zip(ways[0], vals):
        q, a = c[4].value, c[6].value
        if c[4].comment:
            m = re.search(r'实际发(\d+)条.金额应为([\d.]+\d)', c[4].comment.text)
            assert int(m[1]) * 10 == q
            q, a = m[1], m[2]
        add(c[0].value, dt.date(2026, 7, d), S['北仑仓'], c[2].value, way, q, a, n, 'Sheet1', c[3].value, c[5].value)

# ---- 黄埔 5月 (corrected file only)
n = '广州黄埔仓5月出入库(更正后).xlsx'
g = grid(book(n, data_only=True).active)
assert '以本表为准' in g[1][0]
for r in g[4:]:
    if not isinstance(r[0], int):
        continue
    d = re.fullmatch(r'(?:2026[./])?(\d+)[./月](\d+)日?', r[2])
    d = dt.date(2026, int(d[1]), int(d[2]))
    assert r[1].startswith('GZ' + d.strftime('%Y%m%d'))
    assert r[3] in ('同上', '广州黄埔仓')
    assert dec(r[8]) > 0 or '冲红' in r[11]
    add(r[1], d, S['广州黄埔仓'], r[4], {'收': '入库', '发': '出库'}[r[6]], r[8], r[10], n, '5月', r[5], r[9])

# ---- 黄埔 6月 csv
n = '黄埔仓6月.csv'
cnt = 0
for line in text(n, 'gbk').splitlines()[2:]:
    p = line.split(',')
    if p[0].startswith('以上共'):
        assert int(re.search(r'\d+', p[0])[0]) == cnt
        continue
    cnt += 1
    tail, name = p[-5:], ','.join(p[3:-5])
    code = p[2].replace('O', '0')
    d = re.fullmatch(r'(\d+)月(\d+)日', p[0])
    if not re.fullmatch(r'[\d.]+', tail[3]):
        open_items.append((p[1], n, tail[3]))
        continue
    add(p[1], dt.date(2026, int(d[1]), int(d[2])), S['黄埔仓'], code, {'进': '入库', '出': '出库'}[tail[0]], tail[1], tail[3], n, '', name, tail[2])

# ---- 黄埔 4月 matrix
n = '黄埔4月门店配送分拨表.xlsx'
ws = book(n, data_only=True).active
span = {}
for mr in ws.merged_cells.ranges:
    for c in range(mr.min_col, mr.max_col + 1):
        if mr.min_row == mr.max_row == 2:
            span[c] = ws.cell(2, mr.min_col).value
for c in range(5, ws.max_column):
    doc, d = ws.cell(3, c).value, span.get(c) or ws.cell(2, c).value
    assert doc.startswith('PS' + d.strftime('%m%d'))
    tot = 0
    for i in range(6, ws.max_row):
        q = ws.cell(i, c).value
        if q in (None, '-', 0):
            continue
        tot += q
        add(doc, d, S['黄埔仓'], ws.cell(i, 1).value, '出库', q, dec(q) * dec(ws.cell(i, 4).value), n, '分拨', ws.cell(i, 2).value, ws.cell(i, 3).value)
    assert tot == ws.cell(ws.max_row, c).value

# ---- 黄埔 8月, formulas without results
n = '黄埔仓8月.xlsx'
assert all(r[8] is None or r[8] == '金额' for r in grid(book(n, data_only=True).active))
doc = d = None
for i, r in enumerate(grid(book(n).active), 1):
    if not isinstance(r[5], (int, float)):
        continue
    if r[1]:
        d, doc = r[0], r[1]
    assert r[8] in ('=F%d*H%d' % (i, i), '=F%d*#REF!' % i)
    add(doc, d, S['黄埔仓'], r[2], {'入': '入库', '出': '出库'}[r[4]], r[5], dec(r[5]) * dec(r[7]), n, '8月', r[3], r[6])

# ---- 龙泉 WMS, the later export wins
last = {}
for n in ('WMS导出_龙泉_0101-0331.csv', 'WMS导出_龙泉_0301-0430.csv'):
    L = text(n, 'utf-8-sig').splitlines()
    assert L[0].startswith('仓库:成都龙泉仓')
    for r in csv.DictReader(io.StringIO('\n'.join(L[1:]))):
        if r['单据号'] == '合计':
            continue
        key = (r['单据号'].strip(), r['行号'])
        if key in last:
            assert last[key][0] != n
        last[key] = (n, r)
for (doc, line), (n, r) in last.items():
    if r['单据状态'] != '已审核':
        continue
    assert len(doc) == 18
    add(doc, dt.date.fromisoformat(r['业务日期']), S['龙泉'], re.fullmatch(r'="(.+)"', r['物料编码'])[1], r['业务类型'][-2:], r['数量'], r['不含税金额'], n, '',
        r['物料名称'], r['单位'])

# ---- 龙泉 5月
n = '龙泉5月手工补录.xlsx'
prev = None
for r in grid(book(n).active)[3:]:
    r = [prev[i] if x == '〃' else x for i, x in enumerate(r)]
    prev = r
    m = re.fullmatch(r'([\d0-9,.]+)(\D+)', r[4])
    if not m:
        open_items.append((r[1], n, r[4]))
        continue
    code, name = r[3].split(' ', 1)
    add(r[1], dt.date(2026, *map(int, r[0].split('/'))), S['龙泉'], code, {'进': '入库', '出': '出库'}[r[2]], m[1], r[5], n, '补录', name, m[2])

# ---- 武清 Q1
n = '天津武清仓一季度.xlsx'
g = grid(book(n, data_only=True).active)
assert g[1][7] == '金额单位:千元'
way = doc = d = None
for r in g[2:]:
    if r[0] in ('一、入库', '二、出库'):
        way = r[0][-2:]
    elif isinstance(r[5], (int, float)):
        if r[0]:
            doc, d = r[0], r[1]
        add(doc, d, S['武清'], BYOLD.get(r[2], r[2]), way, r[5], dec(r[6]) * 1000, n, 'Q1', r[3], r[4])

# ---- 武清 Q2
n = '天津仓二季度.xlsx'
wb = book(n, data_only=True)
assert wb.epoch.year == 1904
for sh in ('4月', '5月', '6月'):
    g = grid(wb[sh])
    h = next(i for i, r in enumerate(g) if '单号' in r)
    for r in g[h + 1:]:
        r = dict(zip(g[h], r))
        if '待查' in (r.get('备注') or ''):
            open_items.append((r['单号'], n, r['备注']))
            continue
        assert r['日期'].month == int(sh[0])
        add(r['单号'], r['日期'], S['武清'], r['物料编码'], r['方向'], r['数量'], dec(r['金额(万元)']) * 10000, n, sh, r['物料名称'], r['单位'])

# ---- 东西湖
n = 'DXH_stock_ledger_Q1.csv'
L = [x.split('\t') for x in text(n, 'utf-16').splitlines()]
for r in L[1:]:
    if len(r) < 9 or r[0] == 'OPENING':
        continue
    d = dt.datetime.strptime(r[1], '%d/%m/%Y')
    assert d.month <= 3 and bool(r[5]) != bool(r[6])
    add(r[0], d, S[r[2]], r[3], '入库' if r[5] else '出库', r[5] or r[6], r[8], n, '', r[4], r[7])
n = 'DXH_stock_ledger_Q2.csv'
big = 0
for r in csv.reader(io.StringIO(text(n, 'utf-8'))):
    if r[0] == 'Doc No.':
        continue
    d = dt.datetime.strptime(r[2], '%m/%d/%Y')
    big += d.day > 12
    assert 4 <= d.month <= 6
    nm = M[r[4]]['name']
    assert len(nm) == len(r[5]) and all(b == '?' or a == b for a, b in zip(nm, r[5]))
    add(r[0], d, S[r[3]], r[4], {'IN': '入库', 'OUT': '出库'}[r[1]], r[6], r[8], n, '', None, r[7])
assert big > 10

# ---- 松江 SAP
n = 'MB51_1070_202601-06.csv'
for line in text(n, 'gbk').splitlines()[4:]:
    p = line.split(';')
    if p[0] == '*':
        continue
    neg = p[9].endswith('-')
    assert neg == p[11].endswith('-') == (p[4] in ('601', '201'))
    code = BYINT[int(p[2])] if p[2].isdigit() else p[2]
    add(p[6], dt.datetime.strptime(p[8], '%d.%m.%Y'), S[p[1]], code, '出库' if neg else '入库', p[9].rstrip('-'), p[11].rstrip('-'), n, '', p[3], p[10])

# ---- transfers
n = '仓间调拨2026上半年(物流组).xlsx'
doubt = {x[0] for x in open_items if x[0].startswith('DB')}
for r in grid(book(n, data_only=True).active)[1:]:
    add(r[0], r[1], S[r[3]], r[5], '出库', r[7], r[9], n, '调拨', r[6], r[8])
    if r[2] == '在途' or r[0] in doubt:
        continue
    d = r[2] if isinstance(r[2], dt.datetime) else dt.datetime.strptime(str(r[2]), '%Y%m%d')
    assert 0 < (d - r[1]).days < 7
    add(r[0], d, S[r[4]], r[5], '入库', r[7], r[9], n, '调拨', r[6], r[8])

# ---- 松江 scans
n = '松江扫码记录8月.csv'
seen = {}
for r in csv.DictReader(io.StringIO(text(n, 'utf-8-sig'))):
    if r['流水号'] in seen:
        assert seen[r['流水号']] == r
        continue
    seen[r['流水号']] = r
    code = BYNAME[r['名称']]
    c = r['编码']
    if c.isdigit():
        assert BYINT[int(c)] == code
    elif '月' in c:
        assert tuple(map(int, re.findall(r'\d+', c))) == tuple(map(int, code.split('-')))
    else:
        assert float(c) == float(code)
    d = dt.date(1899, 12, 30) + dt.timedelta(int(float(r['扫码时间'])))
    assert d.month == 8
    add(r['流水号'], d, S[r['库位'][:2]], code, {'收': '入库', '发': '出库'}[r['收/发']], r['数量'], r['金额'], n, '', r['名称'], r['单位'])

# ---- 松江 chat
n = '松江9月群接龙.xlsx'
item, corr = {}, {}
for (s,) in grid(book(n).active):
    s = s or ''
    m = re.fullmatch(r'(\d+)\. (\d+)/(\d+) (?:(入|出) )?(\S+) (.+) ([\d.]+)(\D+?) ([\d.]+)元 (SJ\d{4}-\d+) \S+', s)
    if m:
        item[int(m[1])] = list(m.groups())
    m = re.search(r'第(\d+)条写错了.数量是(\d+)不是(\d+).金额([\d.]+)', s)
    if m:
        assert item[int(m[1])][6] == m[3]
        item[int(m[1])][6], item[int(m[1])][8] = m[2], m[4]
        corr[int(m[1])] = 1
assert sorted(item) == list(range(1, 19)) and len(corr) == 1
for v in item.values():
    if not v[3]:
        open_items.append((v[9], n, 'no direction'))
        continue
    add(v[9], dt.date(2026, int(v[1]), int(v[2])), S['松江'], v[4], {'入': '入库', '出': '出库'}[v[3]], v[6], v[8], n, 'Sheet1', v[5], v[7])

# ---- returns
n = '退货登记2026.xlsx'
wb = book(n, data_only=True)
for sh, way, sign in (('客户退货', '入库', 1), ('退供应商', '出库', -1)):
    for r in grid(wb[sh])[2:]:
        if not r[1] or '取消退货' in (r[8] or ''):
            continue
        y, m, d = map(int, r[1].split('.'))
        assert r[5] * sign > 0 and r[7] * sign > 0
        try:
            day = dt.date(2000 + y, m, d)
        except ValueError:
            open_items.append((r[0], n, r[1]))
            continue
        add(r[0], day, S[r[2]], BYNAME[r[4]], way, dec(r[5]) * sign, dec(r[7]) * sign, n, sh, r[4], r[6])

# ---- files that cannot be opened
for n in ('天津武清仓7月.xlsx', '~$广州黄埔仓5月出入库(更正后).xlsx'):
    try:
        book(n)
        raise SystemExit('should not open: ' + n)
    except Exception as e:
        assert type(e).__name__ == 'BadZipFile', e

# ================================================================== compare
T = json.load(open(os.path.join(HERE, 'truth.json'), encoding='utf-8'))
t = [(r['doc'], r['date'], r['store'], r['code'], r['item'], r['way'], dec(r['qty']).normalize(), r['unit'], dec(r['amount']).normalize(), r['file'], r['sheet'])
     for r in T['rows']]
a, b = Counter(rows), Counter(t)
for x in list((a - b).elements())[:15]:
    print('only from files:', x)
for x in list((b - a).elements())[:15]:
    print('only in truth  :', x)
tot = sum(Decimal(str(r[8])) for r in rows)
print('rows from files', len(rows), ' truth', len(t), ' equal', a == b)
print('total from files', tot, ' truth', T['totals']['CNY'], ' equal', tot == Decimal(str(T['totals']['CNY'])))
ua = sorted((x[0], x[1]) for x in open_items)
ub = sorted((u['row']['doc'], u['file']) for u in T['undecidable'])
print('undecidable from files', ua, ' equal', ua == ub)
named = {f['file'] for f in T['files']}
print('files on disk = files in truth:', named == set(os.listdir(F)), len(named))
# one key, one row, unless line numbers prove otherwise
k = Counter((r[0], r[2], r[3], r[5]) for r in rows)
print('same slip+store+code+direction more than once:', [x for x, c in k.items() if c > 1])
per = Counter(r[9] for r in rows)
for f in sorted(named):
    print('%4d  %s' % (per.get(f, 0), f))
print('stores', Counter(r[2] for r in rows))
print('in/out', Counter(r[5] for r in rows), 'negative', [(r[0], r[5], str(r[6])) for r in rows if r[6] < 0])
