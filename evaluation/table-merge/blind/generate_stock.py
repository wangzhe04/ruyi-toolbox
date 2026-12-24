# -*- coding: utf-8 -*-
"""盲测用的文件夹：一家贸易公司七个仓库的出入库流水，十来个人各记各的。

由另一个代理写成，它没有看过 generate.py、generate_expenses.py，也没有看过受测的做法。只改了一处：输出位置从参数来，不清空已有的文件夹。

    <如意 Full 包里的 python.exe> generate_stock.py <空文件夹>
"""
import os, io, re, json, random, sys, zipfile
import datetime as dt
import xlsxwriter
import openpyxl
from openpyxl.styles import Font

HERE = os.path.abspath(sys.argv[1])
FILES = os.path.join(HERE, 'files')
os.makedirs(FILES, exist_ok=True)
if os.listdir(FILES):
    raise SystemExit("要一个空文件夹：%s" % FILES)
R = random.Random(20261224)
D = dt.date

# ------------------------------------------------------------------ master data
ITEMS = [  # new code, name, unit, old code, base price
    ('010012', '六角螺栓 M8×30', '个', 'LS-0801', 0.86),
    ('010013', '六角螺栓 M10×40', '个', 'LS-1002', 1.24),
    ('010025', '内六角螺钉 M6×16', '个', 'LS-0603', 0.42),
    ('010108', '平垫圈 Φ8', '个', 'DQ-0008', 0.11),
    ('010230', '膨胀螺栓 M12×100', '套', 'PZ-1210', 2.35),
    ('020003', '五层瓦楞纸箱 600×400×400', '个', 'BZ-0064', 6.80),
    ('020017', '封箱胶带 48mm×100m', '卷', 'BZ-0148', 3.95),
    ('020021', '缠绕膜 500mm×300m', '卷', 'BZ-0350', 28.50),
    ('020044', 'PE袋 30*40,加厚', '包', 'BZ-3040', 12.60),
    ('020050', '珍珠棉 1m×100m', '卷', 'BZ-0901', 96.00),
    ('030007', '丁腈手套 L码', '盒', 'LB-0012', 32.00),
    ('030008', '丁腈手套 M码', '盒', 'LB-0011', 32.00),
    ('030015', '防尘口罩 KN95', '盒', 'LB-0095', 45.00),
    ('030022', '安全帽 蓝色', '顶', 'LB-0202', 26.00),
    ('030031', '反光背心', '件', 'LB-0301', 15.50),
    ('040101', '网线 CAT6 305m', '箱', 'DG-0600', 480.00),
    ('040102', '网线 CAT5E 305m', '箱', 'DG-0500', 355.00),
    ('040120', 'LED灯管 T8 18W', '支', 'DG-1818', 11.20),
    ('040155', '断路器 C32 2P', '个', 'DG-3202', 38.50),
    ('040160', '扎带 4×200', '包', 'DG-0420', 5.20),
    ('050002', '抗磨液压油 46#', '桶', 'YP-0046', 1380.00),
    ('050006', '锂基润滑脂 3#', '千克', 'YP-0003', 18.60),
    ('050011', '切削液', '桶', 'YP-0110', 960.00),
    ('050019', '工业酒精 95%', '千克', 'YP-0095', 9.20),
    ('6E0204', '深沟球轴承 6204-2RS', '个', 'ZC-6204', 8.90),
    ('6E0206', '深沟球轴承 6206-2RS', '个', 'ZC-6206', 12.40),
    ('6E0305', '深沟球轴承 6305-ZZ', '个', 'ZC-6305', 14.60),
    ('2E0015', '直线轴承 LM15UU', '个', 'ZC-0015', 16.80),
    ('08-06', '气动快插接头 PC8-02', '个', 'QD-0802', 3.60),
    ('10-08', '气动快插接头 PC10-03', '个', 'QD-1003', 4.70),
    ('070001', '同步带 HTD-5M-600', '条', 'CD-0600', 42.00),
    ('070009', '液压软管 DN10 2m', '根', 'CD-1002', 68.00),
    ('070012', '不锈钢扎线 1.2mm', '千克', 'CD-0012', 24.50),
    ('080003', '手动液压搬运车 2.5T', '台', 'SB-0025', 1150.00),
    ('080010', '塑料托盘 1200×1000', '块', 'SB-1210', 138.00),
    ('080011', '木托盘 1200×1000', '块', 'SB-1211', 62.00),
]
CODES = [i[0] for i in ITEMS]
NAME = {i[0]: i[1] for i in ITEMS}
UNIT = {i[0]: i[2] for i in ITEMS}
OLD = {i[0]: i[3] for i in ITEMS}
PRICE = {i[0]: i[4] for i in ITEMS}

QP, BL, HP, LQ, WQ, DX, SJ = ('上海青浦仓', '宁波北仑仓', '广州黄埔仓', '成都龙泉仓',
                              '天津武清仓', '武汉东西湖仓', '上海松江仓')
STORES = [  # company code, standard name, other names, SAP location, keeper, since
    ('WH01', QP, '青浦、青浦库、上海仓(松江启用以前的叫法)', '1010', '王敏', '2019-03'),
    ('WH02', BL, '北仑、北仑仓、宁波仓', '1020', '陈国栋', '2019-03'),
    ('WH03', HP, '黄埔、黄埔仓、广州仓', '1030', '李婷', '2020-06'),
    ('WH04', LQ, '龙泉、龙泉仓、成都仓', '1040', '刘洋', '2021-01'),
    ('WH05', WQ, '武清、武清库、天津仓', '1050', '赵磊', '2021-09'),
    ('WH06', DX, '东西湖、武汉仓、DXH(第三方代管)', '1060', '周倩', '2023-04'),
    ('WH07', SJ, '松江、松江库、松江临时库', '1070', '吴芳', '2025-11'),
]
WH = {s[1]: s[0] for s in STORES}

# ------------------------------------------------------------------ helpers
T, UND, NOT, TRAPS, FMETA, DROPPED = [], [], [], [], [], []
FIELDS = ['doc', 'date', 'store', 'code', 'item', 'way', 'qty', 'unit', 'amount']


def zh(s):
    """Chinese punctuation for remarks; item names, codes and numbers stay as they are"""
    s = s.replace('(', '\uff08').replace(')', '\uff09').replace(':', '\uff1a')
    return re.sub(r',(?!\d)', '\uff0c', s)


def num(x):
    x = round(float(x), 4)
    return int(x) if x == int(x) else x


def qty_price(code, whole=False):
    p, u = PRICE[code], UNIT[code]
    if p < 3:
        q = R.randrange(2, 41) * 100
    elif p < 20:
        q = R.randrange(4, 61) * 10
    elif p < 100:
        q = R.randrange(4, 81)
    elif p < 500:
        q = R.randrange(2, 31)
    else:
        q = R.randrange(1, 9)
    if u == '千克' and not whole:
        q = R.randrange(20, 400) + R.choice([0, 0.5])
    c = int(round(p * 100 * R.uniform(.93, 1.07)))
    if u == '千克':
        c += c % 2
    if whole and q % 100:
        c = max(100, int(round(c / 100.0)) * 100)
    return num(q), c


def amt(q, cents):
    a = q * cents
    assert abs(a - round(a)) < 1e-9, (q, cents)
    return num(round(a) / 100.0)


def mk(store, d, way, code, doc, qty=None, cents=None, whole=False):
    if qty is None:
        qty, c = qty_price(code, whole)
        cents = cents or c
    return dict(doc=doc, date=d, store=store, code=code, item=NAME[code], way=way,
                qty=qty, unit=UNIT[code], amount=amt(qty, cents), cents=cents)


HOLI = {D(2026, 1, 1), D(2026, 1, 2), D(2026, 1, 3)} | {D(2026, 2, 15) + dt.timedelta(i) for i in range(9)} \
    | {D(2026, 5, i) for i in range(1, 6)}


def days(a, b):
    out = []
    while a <= b:
        if a.weekday() != 6 and a not in HOLI:
            out.append(a)
        a += dt.timedelta(1)
    return out


def make(store, n, a, b, docfn, items=None, pin=.42, whole=False, sizes=(1, 1, 1, 2, 2, 3)):
    items = items or CODES
    lines = []
    while sum(lines) < n:
        lines.append(min(R.choice(sizes), n - sum(lines)))
    ds = days(a, b)
    rows = []
    for d, l in zip(sorted(R.choice(ds) for _ in lines), lines):
        way = '入库' if R.random() < pin else '出库'
        doc = docfn(d, way)
        for code in R.sample(items, l):
            rows.append(mk(store, d, way, code, doc, whole=whole))
    return rows


def counter(fmt_in, fmt_out, start=1, step=(1,), perday=False):
    """number the slips: fmt gets n and d"""
    st = {}

    def f(d, way):
        k = (way, d if perday else None)
        st[k] = st.get(k, start - 1) + R.choice(step)
        return (fmt_in if way == '入库' else fmt_out).format(n=st[k], d=d)
    return f


def truth(rows, file, sheet='', **extra):
    for r in rows:
        t = {k: r[k] for k in FIELDS}
        t['date'] = r['date'].isoformat()
        t['file'], t['sheet'] = file, sheet
        t.update(extra)
        T.append(t)


def meta(file, traits, data=True):
    FMETA.append({'file': file, 'traits': traits, 'data': data})


def trap(file, trouble):
    TRAPS.append({'file': file, 'trouble': trouble})


def und(r, file, sheet, why, unknown, **over):
    row = {k: r[k] for k in FIELDS}
    row['date'] = r['date'].isoformat() if isinstance(r['date'], D) else r['date']
    row.update(over)
    for k in unknown:
        row[k] = None
    UND.append({'row': row, 'file': file, 'sheet': sheet, 'unknown': unknown, 'why': why})


def drop(file, sheet, doc, why, **k):
    DROPPED.append(dict({'file': file, 'sheet': sheet, 'doc': doc, 'why': why}, **k))


def xw(name, author, **opt):
    wb = xlsxwriter.Workbook(os.path.join(FILES, name), opt)
    wb.set_properties({'author': author, 'created': dt.datetime(2026, 9, 30, 9, 0, 0)})
    return wb


def dtm(d):
    return dt.datetime(d.year, d.month, d.day)


def write_bytes(name, b):
    with open(os.path.join(FILES, name), 'wb') as f:
        f.write(b)


def fix_zip(raw):
    """openpyxl stamps the clock into the file; take it out"""
    out = io.BytesIO()
    zi = zipfile.ZipFile(io.BytesIO(raw))
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
        for n in zi.namelist():
            data = zi.read(n)
            if n == 'docProps/core.xml':
                data = re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', b'2026-09-01T08:30:00Z', data)
            zo.writestr(zipfile.ZipInfo(n, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


HEAD = ['单号', '日期', '仓库', '物料编码', '物料名称', '方向', '数量', '单位', '金额', '备注']


# ------------------------------------------------------------------ transfers are planned first (another file needs one)
def aliased(s):
    return R.choice({QP: ['青浦', '上海仓', '青浦库'], BL: ['北仑', '宁波仓'], HP: ['黄埔', '广州仓'], LQ: ['龙泉', '成都仓'],
                     WQ: ['武清库', '天津仓'], DX: ['东西湖', '武汉仓'], SJ: ['松江临时库', '松江']}[s])


DB = []
_n = 0
for d in sorted(R.sample(days(D(2026, 1, 8), D(2026, 6, 20)), 19)):
    _n += 1
    a, b = R.sample([QP, BL, HP, LQ, WQ, DX, SJ], 2)
    arr = d + dt.timedelta(R.choice([1, 2, 3, 5]))
    for code in R.sample(CODES, R.choice([1, 1, 2])):
        q, c = qty_price(code)
        DB.append(dict(doc='DB26-%03d' % _n, d=d, arr=arr, a=a, b=b, code=code, qty=q, cents=c, amount=amt(q, c)))
_n += 1   # the one whose arrival in Tianjin is in doubt
SHORT = dict(doc='DB26-%03d' % _n, d=D(2026, 6, 22), arr=D(2026, 6, 24), a=QP, b=WQ, code='020003', qty=500, cents=680, amount=3400)
DB.append(SHORT)
_n += 1
DB.append(dict(doc='DB26-%03d' % _n, d=D(2026, 6, 26), arr=D(2026, 6, 29), a=BL, b=DX, code='080010', qty=24, cents=13800, amount=3312))
_n += 1   # still on the road
DB.append(dict(doc='DB26-%03d' % _n, d=D(2026, 6, 29), arr=None, a=HP, b=LQ, code='040155', qty=60, cents=3850, amount=2310))


# ------------------------------------------------------------------ 1  Qingpu Jan-Feb, the head office form
def f01():
    fn = '青浦仓1-2月出入库.xlsx'
    num1 = counter('RK{d:%y%m%d}-{n:02d}', 'CK{d:%y%m%d}-{n:02d}', perday=True)
    jan = make(QP, 27, D(2026, 1, 5), D(2026, 1, 30), num1)
    feb = make(QP, 29, D(2026, 2, 2), D(2026, 2, 28), num1)
    # reversal, in red, of an earlier receipt
    src = next(r for r in jan if r['way'] == '入库')
    rev = dict(src, doc='RK260131-01', date=D(2026, 1, 31), qty=-src['qty'], amount=-src['amount'], note='冲红 ' + src['doc'])
    jan.append(rev)
    old = [mk(QP, D(2025, 12, 30), '出库', '020017', 'CK251230-04'), mk(QP, D(2025, 12, 31), '入库', '030007', 'RK251231-01'),
           mk(QP, D(2025, 12, 31), '出库', '010012', 'CK251231-02')]
    seen, wrong = set(), []
    for r in jan[:14]:
        if r['doc'] not in seen and sum(x['doc'] == r['doc'] for x in jan) == 1:
            wrong.append(r['doc'])
        seen.add(r['doc'])
    wrong = wrong[1:3]
    assert len(wrong) == 2
    wb = xw(fn, '王敏')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'bg_color': '#D9E1F2'})
    t = wb.add_format({'bold': True, 'font_size': 14, 'align': 'center'})
    df, nf, red = (wb.add_format({'num_format': 'yyyy-mm-dd'}), wb.add_format({'num_format': '#,##0.00'}),
                   wb.add_format({'font_color': 'red', 'num_format': '#,##0.00'}))
    ws = wb.add_worksheet('填写说明')
    ws.set_column(0, 0, 100)
    for i, s in enumerate([
        '出入库流水登记表 填写说明(总部仓储部 2026-01-04)',
        '1. 一行写一个物料的一次出入库;一张单上有几个物料就写几行,单号相同。',
        '2. 青浦仓单号 = RK(入库)/CK(出库)+ 年月日六位 + 当天流水号,单号里的日期就是单据日期。其他仓沿用自己的单号。',
        '3. 数量、金额写正数,进还是出看"方向"这一列。只有冲红的单子例外:方向照原单写,数量和金额写负数。',
        '4. 金额写不含税金额,单位是元。',
        '5. 物料编码、名称、单位以《物料主数据》为准。旧编码 2026 年起停用,一律写新编码。',
        '6. 仓库写标准名称,见《仓库对照表》。',
        '7. 仓间调拨由物流组统一登记,各仓不要重复填。调拨算两笔:调出仓按发出日期记出库,调入仓按到货日期记入库,单号相同。',
        '8. 客户退回来的货记入库,退给供应商的记出库,由采购部小钱统一登记,各仓不要重复填。',
        '9. 作废的单子、还没审核的单子都不算。',
        '10. 示例行填的时候请删掉。',
    ]):
        ws.write(i, 0, zh(s), t if i == 0 else None)
    for sh, rows in (('1月', jan), ('2月', feb)):
        ws = wb.add_worksheet(sh)
        ws.set_column(0, 4, 14)
        ws.merge_range(0, 0, 0, 9, zh('出入库流水登记表(2026年%s)' % sh), t)
        ws.write(1, 0, zh('填表人:王敏'))
        for c, h in enumerate(HEAD):
            ws.write(2, c, h, b)
        i = 3
        lst = list(rows)
        if sh == '1月':
            ex = mk(QP, D(2026, 1, 1), '入库', '010012', 'RK260101-01', 1000, 86)
            ex['note'] = zh('示例,填写时请删除')
            lst = [ex] + old + lst
            drop(fn, sh, 'RK260101-01', 'sample row of the form')
            for r in old:
                drop(fn, sh, r['doc'], 'movement of 2025, the request asks for 2026')
        for r in lst:
            f = red if r['qty'] < 0 else nf
            ws.write_string(i, 0, r['doc'])
            d = r['date']
            if r['doc'] in wrong and sh == '1月':
                d = d.replace(year=2025)
            ws.write_datetime(i, 1, dtm(d), df)
            for c, v in ((2, r['store']), (3, r['code']), (4, r['item']), (5, r['way']), (7, r['unit']), (9, r.get('note', ''))):
                if v:
                    ws.write_string(i, c, v)
            ws.write_number(i, 6, r['qty'], red if r['qty'] < 0 else None)
            ws.write_number(i, 8, r['amount'], f)
            i += 1
        if sh == '1月':
            ws.write(i, 0, '合计')
        ws.write_formula(i, 6, '=SUM(G4:G%d)' % i, None, num(sum(r['qty'] for r in lst)))
        ws.write_formula(i, 8, '=SUM(I4:I%d)' % i, nf, num(sum(r['amount'] for r in lst)))
        truth(rows, fn, sh)
    wb.close()
    meta(fn, ['总部模板', '填写说明 sheet', '示例行', '2025 年的行', '年份写错', '冲红负数', '合计行没有标签'])
    trap(fn, 'sample row of the form left in (RK260101-01)')
    trap(fn, 'three rows of December 2025 on top; not part of the 2026 movements')
    trap(fn, 'year typed as 2025 in ' + ', '.join(wrong) + '; the slip number holds the date, so the year is 2026')
    trap(fn, 'reversal RK260131-01: stays 入库 with negative quantity and amount')
    trap(fn, 'sheet 2月 ends with a total row that has no label')


# ------------------------------------------------------------------ 2  Qingpu March: filter left on, strike-through, hidden old sheet
def f02():
    fn = '青浦仓3月出入库.xlsx'
    num1 = counter('RK{d:%y%m%d}-{n:02d}', 'CK{d:%y%m%d}-{n:02d}', perday=True)
    rows = make(QP, 41, D(2026, 3, 2), D(2026, 3, 31), num1)
    cnt = {}
    for r in rows:
        cnt[r['doc']] = cnt.get(r['doc'], 0) + 1
    single = [r for r in rows if cnt[r['doc']] == 1]
    void = [next(r for r in single if r['way'] == '入库'), [r for r in single if r['way'] == '出库'][2],
            [r for r in single if r['way'] == '入库'][-1]]
    vd = {r['doc'] for r in void}
    assert len(vd) == 3
    wb = xw(fn, '王敏')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'bg_color': '#D9E1F2'})
    F = {}
    for s in (False, True):
        o = {'font_strikeout': True, 'font_color': '#7F7F7F'} if s else {}
        F[s] = (wb.add_format(o), wb.add_format(dict(o, num_format='yyyy-mm-dd')), wb.add_format(dict(o, num_format='#,##0.00')))
    ws = wb.add_worksheet('3月')
    ws.set_column(0, 4, 14)
    for c, h in enumerate(HEAD):
        ws.write(0, c, h, b)
    for i, r in enumerate(rows, 1):
        p, df, nf = F[r['doc'] in vd]
        ws.write_string(i, 0, r['doc'], p)
        ws.write_datetime(i, 1, dtm(r['date']), df)
        for c, v in ((2, r['store']), (3, r['code']), (4, r['item']), (5, r['way']), (7, r['unit'])):
            ws.write_string(i, c, v, p)
        ws.write_number(i, 6, r['qty'], p)
        ws.write_number(i, 8, r['amount'], nf)
        if r['way'] == '出库':
            ws.set_row(i, None, None, {'hidden': True})
    ws.autofilter(0, 0, len(rows), 9)
    ws.filter_column(5, 'x == 入库')
    ws.write(len(rows) + 2, 0, zh('注:划了删除线的是作废单'))
    old = wb.add_worksheet('3月(旧)勿用')
    for c, h in enumerate(HEAD):
        old.write(0, c, h, b)
    for i, r in enumerate(rows[:24], 1):
        q = num(r['qty'] * 2) if i % 4 == 0 else r['qty']
        for c, v in enumerate([r['doc'], r['date'].isoformat(), r['store'], r['code'], r['item'], r['way'], q, r['unit'], amt(q, r['cents'])]):
            old.write(i, c, v)
    old.hide()
    ws = wb.add_worksheet('运费')
    for c, h in enumerate(['单号', '日期', '承运商', '车牌', '金额']):
        ws.write(0, c, h, b)
    outs = sorted({(r['date'], r['doc']) for r in rows if r['way'] == '出库' and r['doc'] not in vd})[:9]
    for i, (d, doc) in enumerate(outs, 1):
        for c, v in enumerate([doc, d.isoformat(), R.choice(['德邦', '安能', '顺心捷达']), '沪A%05d' % R.randrange(10000, 99999), R.randrange(12, 60) * 10]):
            ws.write(i, c, v)
    wb.close()
    truth([r for r in rows if r['doc'] not in vd], fn, '3月')
    for x in sorted(vd):
        drop(fn, '3月', x, 'struck through = void, says the note under the table')
    NOT.append({'file': fn, 'sheet': '3月(旧)勿用', 'reason': 'hidden old draft of the same month, named "do not use"'})
    NOT.append({'file': fn, 'sheet': '运费', 'reason': 'freight costs, no stock movement'})
    meta(fn, ['筛选未取消', '隐藏行', '删除线作废', '隐藏旧表', '运费表'])
    trap(fn, 'filter left on: all 出库 rows are hidden but are real')
    trap(fn, 'three void slips are marked only by strike-through; the meaning stands under the table')
    trap(fn, 'hidden sheet with an old draft of the same slips, some with other quantities')
    trap(fn, 'sheet 运费 has 单号/日期/金额 but is freight, not movements')


# ------------------------------------------------------------------ 3  Qingpu April: two header rows, corrections on a second sheet
def f03():
    fn = '青浦4月.xlsx'
    num1 = counter('RK{d:%y%m%d}-{n:02d}', 'CK{d:%y%m%d}-{n:02d}', perday=True)
    items = [c for c in CODES if c not in ('030007', '030008')]
    rows = make(QP, 36, D(2026, 4, 1), D(2026, 4, 30), num1, items)
    d = D(2026, 4, 14)
    glove = mk(QP, d, '出库', '030008', num1(d, '出库'), 45, 3180)
    rows.append(glove)
    tape = mk(QP, D(2026, 4, 9), '出库', '020017', num1(D(2026, 4, 9), '出库'), 120, 395)
    rows.append(tape)
    rows.sort(key=lambda r: r['date'])
    cnt = {}
    for r in rows:
        cnt[r['doc']] = cnt.get(r['doc'], 0) + 1
    twice = [r for r in rows if r['way'] == '入库' and cnt[r['doc']] == 1 and r['date'] > D(2026, 4, 20)][0]
    wb = xw(fn, '王敏')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'valign': 'vcenter'})
    df, nf = wb.add_format({'num_format': 'm"月"d"日"'}), wb.add_format({'num_format': '#,##0.00'})
    ws = wb.add_worksheet('4月')
    ws.set_column(0, 3, 14)
    ws.merge_range(0, 0, 0, 9, '青浦仓2026年4月收发明细', b)
    ws.merge_range(1, 0, 1, 1, '单据', b)
    ws.merge_range(1, 2, 1, 4, '物料', b)
    ws.merge_range(1, 5, 1, 6, '入库', b)
    ws.merge_range(1, 7, 1, 8, '出库', b)
    ws.merge_range(1, 9, 2, 9, '备注', b)
    for c, h in enumerate(['单号', '日期', '编码', '名称', '单位', '数量', '金额', '数量', '金额']):
        ws.write(2, c, h, b)
    i = 3
    for r in rows:
        for _ in range(2 if r is twice else 1):
            code, q = r['code'], r['qty']
            if r is glove:
                code = '030007'
            if r is tape:
                q = 210
            ws.write_string(i, 0, r['doc'])
            ws.write_datetime(i, 1, dtm(r['date']), df)
            ws.write_string(i, 2, code)
            ws.write_string(i, 3, NAME[code])
            ws.write_string(i, 4, r['unit'])
            c = 5 if r['way'] == '入库' else 7
            ws.write_number(i, c, q)
            ws.write_number(i, c + 1, amt(q, r['cents']), nf)
            i += 1
    ws.write(i, 0, '本月合计', b)
    for c in (6, 8):
        way = '入库' if c == 6 else '出库'
        tot = sum(amt(210 if r is tape else r['qty'], r['cents']) * (2 if r is twice else 1) for r in rows if r['way'] == way)
        L = 'GI'[c == 8]
        ws.write_formula(i, c, '=SUM(%s4:%s%d)' % (L, L, i), nf, num(tot))
    ws = wb.add_worksheet('更正')
    ws.set_column(0, 5, 16)
    ws.write(0, 0, zh('4月表里有几处录错了,月表已锁定不能改,在这里更正。 王敏 5/6'))
    for c, h in enumerate(['单号', '物料编码', '错在哪', '表里写的', '应该是']):
        ws.write(1, c, h, b)
    for i, v in enumerate([
        (tape['doc'], '020017', '数量', '210', '120'),
        (tape['doc'], '020017', '金额', '%.2f' % amt(210, 395), '%.2f' % tape['amount']),
        (glove['doc'], '030007', '物料编码(发的是M码)', '030007', '030008'),
        (twice['doc'], twice['code'], '同一行录了两遍', '2行', '只留1行'),
    ], 2):
        for c, x in enumerate(v):
            ws.write_string(i, c, x)
    wb.close()
    truth(rows, fn, '4月')
    NOT.append({'file': fn, 'sheet': '更正', 'reason': 'list of corrections to sheet 4月; to be applied, not to be joined'})
    drop(fn, '4月', twice['doc'], 'second copy of the line; sheet 更正 says keep one', onlyTheExtraCopy=True)
    meta(fn, ['两层表头', '入库出库分列', '更正表', '没有仓库列'])
    trap(fn, 'two header rows with merged cells; 数量 and 金额 appear twice, direction only in the upper row')
    trap(fn, 'sheet 更正 corrects quantity and amount of %s, the code (and so the name) of %s, and a line typed twice (%s)' % (tape['doc'], glove['doc'], twice['doc']))


# ------------------------------------------------------------------ 4  Beilun: ledger cards, one sheet per item
def f04():
    fn = '北仑仓物料明细账2026上半年.xlsx'
    cards = ['010012', '020021', '020017', '030022', '070009', '050006']
    num1 = counter('NB收{n:04d}', 'NB发{n:04d}', start=11, step=(1, 1, 2))
    rows = []
    for c in cards:
        for d in sorted(R.sample(days(D(2026, 1, 5), D(2026, 6, 28)), R.choice([10, 11, 12]))):
            rows.append(mk(BL, d, '入库' if R.random() < .4 else '出库', c, ''))
    rows.sort(key=lambda r: r['date'])
    for r in rows:
        r['doc'] = num1(r['date'], r['way'])
    src = [r for r in rows if r['code'] == '030022' and r['way'] == '出库'][1]
    rev = dict(src, doc=num1(D(2026, 6, 29), '出库'), date=D(2026, 6, 29), qty=-5, amount=amt(-5, src['cents']), note='冲销%s多发' % src['doc'])
    rows.append(rev)
    wb = xw(fn, '陈国栋')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'valign': 'vcenter'})
    nf, red = wb.add_format({'num_format': '#,##0.00'}), wb.add_format({'font_color': 'red', 'num_format': '#,##0.00'})
    big = wb.add_format({'bold': True, 'font_size': 16, 'align': 'center'})
    for code in cards:
        sh = NAME[code].split(' ')[0]
        ws = wb.add_worksheet(sh)
        mine = [r for r in rows if r['code'] == code]
        ws.merge_range(0, 0, 0, 11, '库 存 物 料 明 细 账', big)
        ws.write(1, 0, '仓库:北仑仓')
        ws.write(1, 3, '物料编码:' + code)
        ws.write(1, 6, '品名:' + NAME[code])
        ws.write(1, 10, '单位:' + UNIT[code])
        ws.merge_range(2, 0, 2, 1, '2026年', b)
        ws.merge_range(2, 2, 3, 2, '凭证号', b)
        ws.merge_range(2, 3, 3, 3, '摘要', b)
        ws.merge_range(2, 4, 2, 6, '收入', b)
        ws.merge_range(2, 7, 2, 9, '发出', b)
        ws.merge_range(2, 10, 2, 11, '结存', b)
        for c, h in enumerate(['月', '日', None, None, '数量', '单价', '金额', '数量', '单价', '金额', '数量', '金额']):
            if h:
                ws.write(3, c, h, b)
        bq = num(sum(r['qty'] for r in mine if r['way'] == '出库') + 40)
        ba = amt(bq, int(PRICE[code] * 100 + .5) // 2 * 2)
        i = 4
        ws.write(i, 3, '上年结转')
        ws.write(i, 10, bq)
        ws.write(i, 11, ba, nf)
        i += 1
        last, Y, k = None, [0, 0, 0, 0], 0
        M = [0, 0, 0, 0]

        def totals(i, m):
            for lab, S in (('本月合计', M), ('本年累计', Y)):
                ws.write(i, 0, m)
                ws.write(i, 3, lab, b)
                for c, v in zip((4, 6, 7, 9), S):
                    ws.write(i, c, num(v), nf if c in (6, 9) else None)
                ws.write(i, 10, num(bq))
                ws.write(i, 11, num(ba), nf)
                i += 1
            return i
        for r in mine:
            m = r['date'].month
            if last and m != last:
                i = totals(i, last)
                M = [0, 0, 0, 0]
            if k and k % 7 == 0:
                for lab in ('过次页', '承前页'):
                    ws.write(i, 3, lab)
                    for c, v in zip((4, 6, 7, 9), Y):
                        ws.write(i, c, num(v), nf if c in (6, 9) else None)
                    ws.write(i, 10, num(bq))
                    ws.write(i, 11, num(ba), nf)
                    i += 1
            if m != last:
                ws.write(i, 0, m)
            last = m
            ws.write(i, 1, r['date'].day)
            ws.write(i, 2, r['doc'])
            ws.write(i, 3, r.get('note') or R.choice(['采购入库', '到货'] if r['way'] == '入库' else ['销售发货', '客户自提', '领用']))
            c = 4 if r['way'] == '入库' else 7
            f = red if r['qty'] < 0 else nf
            ws.write(i, c, r['qty'], red if r['qty'] < 0 else None)
            ws.write(i, c + 1, r['cents'] / 100.0, nf)
            ws.write(i, c + 2, r['amount'], f)
            s = 1 if r['way'] == '入库' else -1
            j = 0 if s > 0 else 2
            for S in (M, Y):
                S[j] += r['qty']
                S[j + 1] += r['amount']
            bq += s * r['qty']
            ba += s * r['amount']
            ws.write(i, 10, num(bq))
            ws.write(i, 11, num(ba), nf)
            i += 1
            k += 1
        totals(i, last)
        truth(mine, fn, sh)
    wb.close()
    meta(fn, ['一物一卡', '月日分列', '收入/发出/结存', '上年结转', '本月合计/本年累计', '过次页/承前页', '红字'])
    trap(fn, 'one sheet per item; code, name and unit stand in the heading, not in the rows')
    trap(fn, 'month and day in two columns, month only on the first row of each month, year in the heading')
    trap(fn, 'opening balance, month totals, running totals and carried-forward lines look like rows')
    trap(fn, 'reversal %s: 发出 -5, stays 出库 with negative figures' % rev['doc'])


# ------------------------------------------------------------------ 5  Beilun July: two lists side by side, dates as decimals
def f05():
    fn = '北仑仓7月.xlsx'
    num1 = counter('NB收{n:04d}', 'NB发{n:04d}', start=201, step=(1, 1, 2))
    L = [1, 2, 3, 6, 8, 9, 10, 10, 13, 15, 16, 18, 20, 20, 22, 24, 28, 30, 31]
    Rr = [1, 1, 2, 4, 7, 9, 9, 10, 11, 14, 14, 17, 18, 20, 21, 22, 23, 25, 27, 29, 30, 30, 31]
    left = [mk(BL, D(2026, 7, x), '入库', c, num1(None, '入库')) for x, c in zip(L, [R.choice(CODES) for _ in L])]
    right = [mk(BL, D(2026, 7, x), '出库', c, num1(None, '出库')) for x, c in zip(Rr, [R.choice(CODES) for _ in Rr])]
    fix = mk(BL, D(2026, 7, 17), '出库', '070001', right[11]['doc'], 50, 4180)
    right[11] = fix
    wb = xw(fn, '陈国栋')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    nf = wb.add_format({'num_format': '#,##0.00'})
    ws = wb.add_worksheet('Sheet1')
    ws.merge_range(0, 0, 0, 14, '北仑仓 2026年7月 进出库登记(按日期先后登)', b)
    ws.merge_range(1, 0, 1, 6, '入 库', b)
    ws.merge_range(1, 8, 1, 14, '出 库', b)
    for off, rows in ((0, left), (8, right)):
        for c, h in enumerate(['单号', '日期', '编码', '品名', '数量', '单位', '金额']):
            ws.write(2, off + c, h, b)
        i = 3
        for r in rows:
            q = 500 if r is fix else r['qty']
            ws.write_string(i, off, r['doc'])
            ws.write_number(i, off + 1, float('7.%d' % r['date'].day))
            ws.write_string(i, off + 2, r['code'])
            ws.write_string(i, off + 3, r['item'])
            ws.write_number(i, off + 4, q)
            ws.write_string(i, off + 5, r['unit'])
            ws.write_number(i, off + 6, amt(q, r['cents']), nf)
            if r is fix:
                ws.write_comment(i, off + 4, zh('多打了一个0,实际发50条,金额应为%.2f。陈国栋 8/2' % r['amount']), {'author': '陈国栋'})
            i += 1
        ws.write(i, off, '合计', b)
        ws.write(i, off + 6, num(sum(amt(500 if r is fix else r['qty'], r['cents']) for r in rows)), nf)
    wb.close()
    truth(left + right, fn, 'Sheet1')
    meta(fn, ['左右两张表', '日期写成小数', '批注更正'])
    trap(fn, 'receipts on the left and issues on the right of one sheet, lists of unequal length')
    trap(fn, 'dates typed as decimals: 7.10, 7.20, 7.30 became 7.1, 7.2, 7.3; the order of the rows tells which day')
    trap(fn, 'cell comment on %s: quantity 50, not 500, and the right amount' % fix['doc'])


# ------------------------------------------------------------------ 6, 7  Huangpu May: superseded file and corrected file, lock file
def f06():
    f1, f2, f3 = '广州黄埔仓5月出入库.xlsx', '广州黄埔仓5月出入库(更正后).xlsx', '~$广州黄埔仓5月出入库(更正后).xlsx'
    counter('GZ{d:%Y%m%d}-{n:02d}', 'GZ{d:%Y%m%d}-{n:02d}', perday=True)
    st = {}

    def num2(d, way):
        st[d] = st.get(d, 0) + 1
        return 'GZ{:%Y%m%d}-{:02d}'.format(d, st[d])
    rows = make(HP, 35, D(2026, 5, 6), D(2026, 5, 30), num2)
    src = [r for r in rows if r['way'] == '出库' and isinstance(r['qty'], int) and r['qty'] >= 20][1]
    last = D(2026, 5, 30)
    rev = dict(src, doc=num2(last, ''), date=last, qty=-10, amount=amt(-10, src['cents']), note=zh('冲红%s,客户少收10' % src['doc']))
    rows.append(rev)
    v1 = []
    changed = {5, 12, 19, 27}
    missing = {8, 22, 23}
    for i, r in enumerate(rows):
        if i in missing:
            continue
        v1.append(dict(r, qty=num(r['qty'] + 10), amount=amt(num(r['qty'] + 10), r['cents'])) if i in changed else r)
    for d in (D(2026, 5, 12), D(2026, 5, 21)):
        v1.append(mk(HP, d, '出库', R.choice(CODES), 'GZ{:%Y%m%d}-91'.format(d)))
    v1.sort(key=lambda r: r['date'])
    cartons = lambda r: max(1, abs(int(r['qty'])) // 50)
    for fn, lst, line in ((f1, v1, '制表:李婷 2026-05-31'), (f2, rows, '制表:李婷 2026-06-03  更正:以本表为准,5月31日发的那份作废')):
        wb = xw(fn, '李婷')
        b = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'bg_color': '#FFF2CC'})
        sec, red = wb.add_format({'italic': True, 'bg_color': '#EDEDED'}), wb.add_format({'font_color': 'red'})
        ws = wb.add_worksheet('5月')
        ws.set_column(1, 5, 15)
        ws.write(0, 0, '广州黄埔仓 2026年5月出入库明细')
        ws.write(1, 0, zh(line))
        for c, h in enumerate(['序号', '单据编号', '业务日期', '仓库', '料号', '品名', '收/发', '件数', '数量', '计量单位', '金额(元)', '备注']):
            ws.write(3, c, h, b)
        i, wk, k = 4, None, 0
        for r in lst:
            w = r['date'].isocalendar()[1]
            if w != wk:
                ws.merge_range(i, 0, i, 11, '第%d周' % w, sec)
                i += 1
                wk = w
            k += 1
            d = r['date']
            ds = ['%d/%d/%d' % (d.year, d.month, d.day), '%d.%d.%d' % (d.year, d.month, d.day), '%d月%d日' % (d.month, d.day)][k % 3]
            q = '{:,}'.format(r['qty']) if k % 4 == 0 else r['qty']
            f = red if r['qty'] < 0 else None
            for c, v in enumerate([k, r['doc'], ds, HP if k == 1 else '同上', r['code'], r['item'], '收' if r['way'] == '入库' else '发',
                                   cartons(r), q, r['unit'], '{:,.2f}'.format(r['amount']) if k % 5 == 0 else r['amount'], r.get('note', '')]):
                if v != '':
                    ws.write(i, c, v, f)
            i += 1
        ws.write(i, 1, '合计')
        ws.write(i, 10, num(sum(r['amount'] for r in lst)))
        wb.close()
    truth(rows, f2, '5月')
    NOT.append({'file': f1, 'sheet': '5月', 'reason': 'superseded by the corrected file of 3 June, which says so in its second line'})
    who = '李婷'
    a = who.encode('gbk')
    write_bytes(f3, (bytes([len(a)]) + a.ljust(54, b' ') + bytes([len(who), 0]) + (who + ' ' * 53).encode('utf-16-le')).ljust(165, b' ')[:165])
    NOT.append({'file': f3, 'reason': 'Excel lock file (165 bytes, only the name of the user)'})
    meta(f1, ['被更正版取代'], False)
    meta(f2, ['更正版', '同上', '周分隔行', '日期写法混用', '文本数字', '件数列', '冲红'])
    meta(f3, ['Excel 锁文件'], False)
    trap(f1, 'older version of the May list: 4 lines with other figures, 3 lines missing, 2 slips that were dropped later')
    trap(f2, '仓库 is 同上 after the first row; week lines between the rows')
    trap(f2, 'three ways to write the date in one column, one of them without a year; some numbers are text with thousands separators')
    trap(f2, '件数 (cartons) next to 数量')
    trap(f2, 'reversal %s: stays 出库 with negative figures' % rev['doc'])
    trap(f3, 'lock file with the ending .xlsx')


# ------------------------------------------------------------------ 8  Huangpu June: GBK csv, comma inside a name without quotes
def f08():
    fn = '黄埔仓6月.csv'
    st = {}

    def num2(d, way):
        st[d] = st.get(d, 0) + 1
        return 'GZ{:%Y%m%d}-{:02d}'.format(d, st[d])
    rows = make(HP, 31, D(2026, 6, 1), D(2026, 6, 30), num2, [c for c in CODES if c != '020044'])
    for x in (4, 11, 17, 25):
        d = D(2026, 6, x)
        rows.append(mk(HP, d, '入库' if x == 11 else '出库', '020044', num2(d, '')))
    rows.sort(key=lambda r: r['date'])
    nums = [r for r in rows if r['code'].startswith('0') and '-' not in r['code'] and r['code'] != '020044']
    letter = {id(nums[6]), id(nums[15])}
    d = D(2026, 6, 18)
    usd = mk(HP, d, '入库', '040155', num2(d, ''), 48, 3850)
    out = ['黄埔仓2026年6月进出库,,,,,,,,', '日期,单号,编码,品名,进/出,数量,单位,金额,备注']
    done = False
    for r in rows + [None]:
        if not done and (r is None or r['date'] > d):
            out.append('6月18日,%s,040155,%s,进,48,个,USD268.80,进口件 汇率等财务通知' % (usd['doc'], NAME['040155']))
            done = True
        if r is None:
            break
        code = r['code'].replace('0', 'O') if id(r) in letter else r['code']
        out.append('%d月%d日,%s,%s,%s,%s,%s,%s,%.2f,' % (r['date'].month, r['date'].day, r['doc'], code, r['item'],
                                                     '进' if r['way'] == '入库' else '出', r['qty'], r['unit'], r['amount']))
    out.append('以上共%d笔,,,,,,,,' % (len(rows) + 1))
    write_bytes(fn, ('\r\n'.join(out) + '\r\n').encode('gbk'))
    truth(rows, fn)
    und(usd, fn, '', 'amount is given in USD and no exchange rate is in any file ("汇率等财务通知")', ['amount'])
    meta(fn, ['GBK', '标题行', '名称里有未加引号的逗号', '编码里的字母O', '外币无汇率', '笔数行'])
    trap(fn, 'GBK text with a title line; dates without a year')
    trap(fn, 'the name "PE袋 30*40,加厚" holds a comma without quotes, so four rows have one cell too many and all later cells move')
    trap(fn, 'two codes typed with the letter O in place of zero')
    trap(fn, 'one receipt in USD without a rate (undecidable)')


# ------------------------------------------------------------------ 9  Huangpu April: matrix, one column per delivery slip
def f09():
    fn = '黄埔4月门店配送分拨表.xlsx'
    items = ['020003', '020017', '020021', '020044', '030007', '030008', '030015', '030022', '040120', '040160']
    ds = sorted(R.sample(days(D(2026, 4, 1), D(2026, 4, 29)), 8))
    cols = []
    for k, d in enumerate(ds):
        for j in range(2 if k % 2 else 1):
            cols.append((d, 'PS%s-%d' % (d.strftime('%m%d'), j + 1), R.choice(['天河店', '番禺店', '白云店', '佛山店', '东莞店'])))
    price = {}
    for c in items:
        price[c] = qty_price(c)[1]
    grid, rows = {}, []
    for c in items:
        for k in range(len(cols)):
            if R.random() < .45:
                grid[c, k] = R.randrange(1, 13) * (10 if PRICE[c] < 15 else 2)
    for k, (d, doc, shop) in enumerate(cols):
        for c in items:
            if (c, k) in grid:
                rows.append(mk(HP, d, '出库', c, doc, grid[c, k], price[c]))
    wb = xw(fn, '李婷')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    df = wb.add_format({'bold': True, 'border': 1, 'align': 'center', 'num_format': 'm/d'})
    nf = wb.add_format({'num_format': '0.00'})
    ws = wb.add_worksheet('分拨')
    n = len(cols)
    ws.merge_range(0, 0, 0, 4 + n, zh('黄埔仓 2026年4月 门店配送分拨表(全部为出库,金额=单价×数量)'), b)
    for i, h in ((1, '日期'), (2, '配送单号'), (3, '门店')):
        ws.merge_range(i, 0, i, 3, h, b)
    k = 0
    while k < n:
        e = k
        while e + 1 < n and cols[e + 1][0] == cols[k][0]:
            e += 1
        if e > k:
            ws.merge_range(1, 4 + k, 1, 4 + e, dtm(cols[k][0]), df)
        else:
            ws.write_datetime(1, 4 + k, dtm(cols[k][0]), df)
        k = e + 1
    for k, (d, doc, shop) in enumerate(cols):
        ws.write(2, 4 + k, doc, b)
        ws.write(3, 4 + k, shop, b)
    ws.write(2, 4 + n, '合计', b)
    for c, h in enumerate(['物料编码', '物料名称', '单位', '单价']):
        ws.write(4, c, h, b)
    for i, c in enumerate(items, 5):
        ws.write_string(i, 0, c)
        ws.write_string(i, 1, NAME[c])
        ws.write_string(i, 2, UNIT[c])
        ws.write_number(i, 3, price[c] / 100.0, nf)
        for k in range(n):
            if (c, k) in grid:
                ws.write_number(i, 4 + k, grid[c, k])
            elif (i + k) % 3 == 0:
                ws.write(i, 4 + k, '-')
            elif (i + k) % 7 == 0:
                ws.write(i, 4 + k, 0)
        ws.write(i, 4 + n, sum(grid.get((c, k), 0) for k in range(n)))
    i = 5 + len(items)
    ws.write(i, 1, '合计')
    for k in range(n):
        ws.write(i, 4 + k, sum(grid.get((c, k), 0) for c in items))
    wb.close()
    truth(rows, fn, '分拨')
    meta(fn, ['交叉表', '一列一张单', '只有单价', '合并日期'])
    trap(fn, 'matrix: every column is a slip (date, number, shop above), every cell a quantity; amount = price × quantity; "-" and 0 mean none')


# ------------------------------------------------------------------ 10  Huangpu August: formulas never calculated, printed pages
def f10():
    fn = '黄埔仓8月.xlsx'
    st = {}

    def num2(d, way):
        st[d] = st.get(d, 0) + 1
        return 'GZ{:%Y%m%d}-{:02d}'.format(d, st[d])
    rows = make(HP, 38, D(2026, 8, 3), D(2026, 8, 31), num2)
    wb = openpyxl.Workbook()
    wb.properties.creator = '李婷'
    ws = wb.active
    ws.title = '8月'
    ws.append(['黄埔仓 2026年8月 出入库明细'])
    head = ['日期', '单号', '编码', '名称', '入/出', '数量', '单位', '单价', '金额']
    i, k, start, prev, storm = 2, 0, None, None, False

    def header(i):
        for c, h in enumerate(head, 1):
            ws.cell(i, c, h).font = Font(bold=True)
        return i + 1

    def sub(i, start):
        ws.cell(i, 4, '本页小计')
        ws.cell(i, 9, '=SUM(I%d:I%d)' % (start, i - 1))
        return i + 1
    i = header(i)
    start = i
    for r in rows:
        if k and k % 13 == 0:
            i = header(sub(i, start))
            start = i
            prev = None
        if not storm and r['date'] >= D(2026, 8, 13):
            ws.cell(i, 1, zh('8月11日、12日台风停工,没有进出库'))
            storm = True
            i += 1
        if r['doc'] != prev:
            ws.cell(i, 1, dtm(r['date'])).number_format = 'yyyy/m/d'
            ws.cell(i, 2, r['doc'])
        prev = r['doc']
        ws.cell(i, 3, r['code'])
        ws.cell(i, 4, r['item'])
        ws.cell(i, 5, '入' if r['way'] == '入库' else '出')
        ws.cell(i, 6, r['qty'])
        ws.cell(i, 7, r['unit'])
        ws.cell(i, 8, r['cents'] / 100.0)
        ws.cell(i, 9, '=F%d*H%d' % (i, i))
        if k in (9, 30):
            ws.cell(i, 9, '=F%d*#REF!' % i)
        ws.cell(i, 9).number_format = '0.00'
        i += 1
        k += 1
    sub(i, start)
    ws.column_dimensions['B'].width = 16
    ws.column_dimensions['D'].width = 26
    buf = io.BytesIO()
    wb.save(buf)
    write_bytes(fn, fix_zip(buf.getvalue()))
    truth(rows, fn, '8月')
    meta(fn, ['公式没有缓存值', '#REF!', '重复表头', '本页小计', '单号留空同上', '夹在中间的说明'])
    trap(fn, 'amounts are formulas without stored results (数量×单价); a plain reader sees nothing')
    trap(fn, 'two amounts are #REF!, but quantity and price stand in the same row')
    trap(fn, 'date and slip number only on the first line of a slip; page totals, repeated headings and a remark about a typhoon between the rows')


# rows of August must skip the two days named in the remark
HOLI |= {D(2026, 8, 11), D(2026, 8, 12)}


# ------------------------------------------------------------------ 11, 12  Longquan: two overlapping WMS exports
def f11():
    f1, f2 = 'WMS导出_龙泉_0101-0331.csv', 'WMS导出_龙泉_0301-0430.csv'
    seq = [12000]

    def num2(d, way):
        seq[0] += R.randrange(3, 60)
        return '{:%Y%m%d}{:010d}'.format(d, seq[0])
    a = make(LQ, 32, D(2026, 1, 5), D(2026, 2, 28), num2, sizes=(1, 1, 1, 2))
    m = make(LQ, 18, D(2026, 3, 2), D(2026, 3, 31), num2, sizes=(1, 1, 1, 2))
    p = make(LQ, 19, D(2026, 4, 1), D(2026, 4, 30), num2, sizes=(1, 1, 1, 1, 2))

    def finish(rows):
        n, prev = 0, None
        for r in rows:
            n = n + 1 if r['doc'] == prev else 1
            prev = r['doc']
            r['line'] = n * 10
            r['st'] = '已审核'
        kind = {}
        for r in rows:
            r['kind'] = kind.setdefault(r['doc'], R.choice(['采购入库', '采购入库', '生产退料入库', '盘盈入库'] if r['way'] == '入库'
                                                           else ['销售出库', '销售出库', '销售出库', '领料出库', '盘亏出库']))
    # one slip with the same item twice, two real lines
    t = next(r for r in a if r['way'] == '出库' and r['date'] > D(2026, 1, 20))
    a.insert(a.index(t) + 1, dict(t))
    for x in (a, m, p):
        finish(x)
    cnt = {}
    for r in a + m + p:
        cnt[r['doc']] = cnt.get(r['doc'], 0) + 1
    for lst, idx, s in ((a, 2, '已作废'), (a, 6, '草稿'), (p, 1, '已作废'), (p, 4, '草稿')):
        [r for r in lst if cnt[r['doc']] == 1][idx]['st'] = s
    ms = [r for r in m if cnt[r['doc']] == 1]
    draft, later_void = ms[2], ms[4]
    m1 = []
    for r in m:
        r1 = dict(r)
        if r is draft:
            r1['st'] = '草稿'
            r1['qty'] = num(r['qty'] + 20)
            r1['amount'] = amt(r1['qty'], r['cents'])
        m1.append(r1)
    later_void['st'] = '已作废'
    m2 = m

    def text(rows, stamp, rng, upto):
        out = ['仓库:成都龙泉仓,单据日期:%s,导出时间:%s,操作员:刘洋' % (rng, stamp),
               '单据号,行号,业务类型,单据状态,创建时间,业务日期,物料编码,物料名称,数量,单位,不含税金额,税率,价税合计']
        for r in rows:
            made = dt.datetime(r['date'].year, r['date'].month, r['date'].day, 8 + int(r['doc'][-1]), int(r['doc'][-2:]) % 60, 7) \
                + dt.timedelta([0, 0, 1, 2][int(r['doc'][-3:]) % 4])
            made = min(made, upto)
            name = '"%s"' % r['item'] if ',' in r['item'] else r['item']
            c = round(r['amount'] * 100)
            out.append('%s\t,%d,%s,%s,%s,%s,="%s",%s,%s,%s,%.2f,13%%,%.2f' % (
                r['doc'], r['line'], r['kind'], r['st'], made.strftime('%Y-%m-%d %H:%M:%S'), r['date'].isoformat(), r['code'], name, r['qty'],
                r['unit'], r['amount'], (c + (c * 13 + 50) // 100) / 100.0))
        out.append('合计,,,,,,,,%s,,%.2f,,' % (num(sum(r['qty'] for r in rows)), sum(r['amount'] for r in rows)))
        return ('\r\n'.join(out) + '\r\n').encode('utf-8-sig')
    write_bytes(f1, text(a + m1, '2026-04-01 08:55:12', '2026-01-01~2026-03-31', dt.datetime(2026, 4, 1, 8, 30, 0)))
    write_bytes(f2, text(m2 + p, '2026-05-06 09:20:41', '2026-03-01~2026-04-30', dt.datetime(2026, 5, 6, 9, 0, 0)))
    ok = lambda rows: [r for r in rows if r['st'] == '已审核']
    truth(ok(a), f1)
    truth(ok(m2), f2, alsoIn=[f1])
    truth(ok(p), f2)
    for fn, lst in ((f1, a), (f2, m2 + p)):
        for r in lst:
            if r['st'] != '已审核':
                drop(fn, '', r['doc'], 'status ' + r['st'])
    meta(f1, ['系统导出', 'UTF-8 BOM', '参数行', '状态列', '18位单号', '="编码"', '含税/不含税', '合计行'])
    meta(f2, ['系统导出', '与上一份3月重叠', '状态后来变了'])
    trap(f1, 'line with export settings above the headings, total line below; 18-digit slip numbers with a tab; codes written ="010012"')
    trap(f1, '不含税金额 and 价税合计 side by side (the head office form wants the first), 创建时间 and 业务日期 side by side')
    trap(f1, 'void and draft slips do not count')
    trap(f1, 'slip %s has the same item and quantity on two line numbers: two real rows' % t['doc'])
    trap(f2, 'March is in both exports; the later export is right: %s was a draft with another quantity and is now approved, %s was approved and is now void'
         % (draft['doc'], later_void['doc']))


# ------------------------------------------------------------------ 13  Longquan May: by hand while the system was down
def f13():
    fn = '龙泉5月手工补录.xlsx'
    seq = [0]

    def num2(d, way):
        seq[0] += 1
        return '补05%02d-%02d' % (d.day, seq[0])
    rows = make(LQ, 21, D(2026, 5, 11), D(2026, 5, 14), num2, sizes=(1, 2, 3, 3))
    lost = mk(LQ, D(2026, 5, 13), '出库', '070009', num2(D(2026, 5, 13), ''), 16, 7200)
    fw = lambda s: s.translate({ord(x): 0xFEE0 + ord(x) for x in '0123456789'})
    wb = xw(fn, '刘洋')
    b = wb.add_format({'bold': True, 'border': 1})
    ws = wb.add_worksheet('补录')
    ws.set_column(0, 5, 18)
    ws.write(0, 0, zh('5月11日—14日系统停机,这几天手工登记,WMS里没有,后面也没有补进系统'))
    for c, h in enumerate(['日期', '单号', '进出', '物料', '数量', '金额']):
        ws.write(2, c, h, b)
    i, prev, k = 3, None, 0
    lst = rows + [lost]
    lst.sort(key=lambda r: r['date'])
    for r in lst:
        same = prev is not None and prev['doc'] == r['doc']
        sd = prev is not None and prev['date'] == r['date']
        ws.write(i, 0, '〃' if sd else '5/%d' % r['date'].day)
        ws.write(i, 1, '〃' if same else r['doc'])
        ws.write(i, 2, '〃' if same else ('进' if r['way'] == '入库' else '出'))
        ws.write(i, 3, r['code'] + ' ' + r['item'])
        q = '{:,}'.format(r['qty']) if k % 3 == 0 else str(r['qty'])
        if k % 5 == 2:
            q = fw(q)
        ws.write(i, 4, zh('看不清(单子泡水了)') if r is lost else q + r['unit'])
        ws.write(i, 5, '¥{:,.2f}'.format(r['amount']) if k % 2 == 0 else '%.2f元' % r['amount'])
        prev = r
        i += 1
        k += 1
    wb.close()
    truth(rows, fn, '补录')
    und(lost, fn, '补录', 'quantity unreadable ("看不清(单子泡水了)"); the amount alone does not give it because the price of this item differs from slip to slip', ['qty'])
    meta(fn, ['手工登记', '同上符号', '编码和名称在一格', '数量带单位', '全角数字', '金额带符号', '看不清'])
    trap(fn, 'code and name in one cell, quantity with its unit in one cell, amounts with ¥ or 元, some full-width digits, 〃 for "as above"')
    trap(fn, 'one quantity unreadable (undecidable)')


# ------------------------------------------------------------------ 14  Wuqing first quarter: sections, merged cells, thousands of yuan, old codes
def f14():
    fn = '天津武清仓一季度.xlsx'
    num1 = counter('WQ-R{n:03d}', 'WQ-C{n:03d}')
    rows = make(WQ, 44, D(2026, 1, 6), D(2026, 3, 31), num1, whole=True, sizes=(1, 1, 2, 3))
    wb = xw(fn, '赵磊')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    m, md = wb.add_format({'valign': 'vcenter'}), wb.add_format({'valign': 'vcenter', 'num_format': 'yyyy"年"m"月"d"日"'})
    nf, rt = wb.add_format({'num_format': '#,##0.000'}), wb.add_format({'align': 'right'})
    ws = wb.add_worksheet('Q1')
    ws.set_column(0, 3, 17)
    ws.merge_range(0, 0, 0, 7, '天津武清仓2026年一季度出入库', b)
    ws.write(1, 7, '金额单位:千元', rt)
    i = 2
    kk = 0
    for title, way in (('一、入库', '入库'), ('二、出库', '出库')):
        ws.write(i, 0, title, b)
        i += 1
        for c, h in enumerate(['单号', '日期', '编码', '名称', '单位', '数量', '金额', '经办']):
            ws.write(i, c, h, b)
        i += 1
        lst = [r for r in rows if r['way'] == way]
        k = 0
        while k < len(lst):
            e = k
            while e + 1 < len(lst) and lst[e + 1]['doc'] == lst[k]['doc']:
                e += 1
            if e > k:
                ws.merge_range(i, 0, i + e - k, 0, lst[k]['doc'], m)
                ws.merge_range(i, 1, i + e - k, 1, dtm(lst[k]['date']), md)
            else:
                ws.write(i, 0, lst[k]['doc'], m)
                ws.write_datetime(i, 1, dtm(lst[k]['date']), md)
            for r in lst[k:e + 1]:
                kk += 1
                ws.write_string(i, 2, r['code'] if kk % 5 in (0, 3) else OLD[r['code']])
                ws.write_string(i, 3, r['item'])
                ws.write_string(i, 4, r['unit'])
                ws.write_number(i, 5, r['qty'])
                ws.write_number(i, 6, round(r['amount'] / 1000.0, 3), nf)
                ws.write_string(i, 7, R.choice(['赵磊', '小孟']))
                i += 1
            k = e + 1
        ws.write(i, 0, '小计', b)
        ws.write(i, 6, round(sum(r['amount'] for r in lst) / 1000.0, 3), nf)
        i += 2
        truth(lst, fn, 'Q1')
    wb.close()
    meta(fn, ['按方向分段', '合并单元格', '金额单位千元', '旧编码', '小计'])
    trap(fn, 'direction only in the section titles 一、入库 / 二、出库; slip number and date in merged cells')
    trap(fn, 'amounts in thousand yuan; the unit stands only at the top right of the sheet')
    trap(fn, 'most codes are the old ones; the item master gives the new ones')


# ------------------------------------------------------------------ 15  Wuqing second quarter: 1904 dates, 10 000 yuan, other column order per sheet
def f15():
    fn = '天津仓二季度.xlsx'
    num1 = counter('WQ-R{n:03d}', 'WQ-C{n:03d}', start=101)
    wb = xw(fn, '赵磊', date_1904=True)
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    df, nf, _plain = wb.add_format({'num_format': 'yyyy-mm-dd'}), wb.add_format({'num_format': '0.0000'}), None
    order = {4: ['单号', '日期', '方向', '物料编码', '物料名称', '数量', '单位', '金额(万元)'],
             5: ['日期', '单号', '物料编码', '物料名称', '方向', '单位', '数量', '经手人', '金额(万元)', '备注'],
             6: ['单号', '日期', '方向', '物料编码', '物料名称', '数量', '单位', '金额(万元)', '备注']}
    piv = {}
    for mth in (4, 5, 6):
        sh = '%d月' % mth
        rows = make(WQ, 14, D(2026, mth, 1), D(2026, mth, 30), num1, whole=True)
        lst = list(rows)
        if mth == 6:
            short = mk(WQ, SHORT['arr'], '入库', SHORT['code'], SHORT['doc'], 480, SHORT['cents'])
            short['note'] = zh('调拨到货,比调拨表少20,待查')
            lst.append(short)
            lst.sort(key=lambda r: r['date'])
            und(short, fn, sh, 'the transfer list of the logistics group says 500 arrived, this sheet says 480 and "待查"; nothing in the folder says which is right. '
                'Only the arrival in Tianjin is in doubt, the issue in Qingpu (500) stands.', ['qty', 'amount'])
            UND[-1]['alsoIn'] = '仓间调拨2026上半年(物流组).xlsx'
        ws = wb.add_worksheet(sh)
        ws.set_column(0, 4, 14)
        top = {4: 0, 5: 2, 6: 1}[mth]
        if top:
            ws.write(0, 0, '武清仓%s出入库' % sh)
        for c, h in enumerate(order[mth]):
            ws.write(top, c, h, b)
        for i, r in enumerate(lst, top + 1):
            v = {'单号': r['doc'], '日期': r['date'], '方向': r['way'], '物料编码': r['code'], '物料名称': r['item'], '数量': r['qty'],
                 '单位': r['unit'], '金额(万元)': round(r['amount'] / 10000.0, 4), '经手人': '小孟', '备注': r.get('note', '')}
            for c, h in enumerate(order[mth]):
                if h == '日期':
                    ws.write_datetime(i, c, dtm(v[h]), df)
                elif h == '金额(万元)':
                    ws.write_number(i, c, v[h], nf)
                elif v[h] != '':
                    ws.write(i, c, v[h])
            piv.setdefault(r['item'], {}).setdefault(mth, 0)
            piv[r['item']][mth] += r['qty']
        truth(rows, fn, sh)
    ws = wb.add_worksheet('透视')
    for c, h in enumerate(['物料名称', '4月', '5月', '6月', '总计']):
        ws.write(2, c, h, b)
    ws.write(0, 0, '求和项:数量')
    for i, n in enumerate(sorted(piv), 3):
        ws.write(i, 0, n)
        for c, mth in enumerate((4, 5, 6), 1):
            if mth in piv[n]:
                ws.write(i, c, piv[n][mth])
        ws.write(i, 4, sum(piv[n].values()))
    wb.close()
    NOT.append({'file': fn, 'sheet': '透视', 'reason': 'pivot of the three month sheets'})
    meta(fn, ['1904 日期系统', '万元', '每个 sheet 列序不同', '透视表'])
    trap(fn, 'workbook with the 1904 date system: raw serial numbers read as 1900 dates are four years off')
    trap(fn, 'amounts in 万元; column order and header row differ from sheet to sheet')
    trap(fn, 'the arrival of transfer %s is entered here too, with another quantity and "待查" (undecidable)' % SHORT['doc'])


# ------------------------------------------------------------------ 16  Wuqing July: cannot be opened
def f16():
    fn = '天津武清仓7月.xlsx'
    tmp = io.BytesIO()
    wb = xlsxwriter.Workbook(tmp, {'in_memory': True})
    wb.set_properties({'author': '赵磊', 'created': dt.datetime(2026, 8, 3, 9, 0, 0)})
    ws = wb.add_worksheet('7月')
    for i in range(40):
        ws.write_row(i, 0, ['WQ', i, R.random()])
    wb.close()
    raw = tmp.getvalue()
    write_bytes(fn, raw[:40] + b'\0' * (len(raw) - 40 + 6000))
    NOT.append({'file': fn, 'reason': 'damaged: only the first 40 bytes are real, the rest is zeros. Nothing can be read; a good result says that July of 天津武清仓 is missing.'})
    meta(fn, ['文件损坏打不开'], False)
    trap(fn, 'file cannot be opened; must be reported as missing, not passed over')


# ------------------------------------------------------------------ 17, 18  Donghu: English exports of a third-party store
def f17():
    f1, f2 = 'DXH_stock_ledger_Q1.csv', 'DXH_stock_ledger_Q2.csv'
    num1 = counter('GRN-26-{n:05d}', 'GDN-26-{n:05d}', start=40, step=(1, 2, 3))
    q1 = make(DX, 48, D(2026, 1, 5), D(2026, 3, 31), num1)
    q2 = make(DX, 45, D(2026, 4, 1), D(2026, 6, 30), num1)
    out = ['Doc No.\tPosting Date\tWarehouse\tSKU\tDescription\tIn Qty\tOut Qty\tUoM\tAmount (CNY)\tRemark']
    for c in sorted({r['code'] for r in q1})[:7]:
        q, p = qty_price(c)
        out.append('OPENING\t01/01/2026\tWH06\t%s\t%s\t%s\t\t%s\t%.2f\tOpening balance' % (c, NAME[c], q, UNIT[c], amt(q, p)))
    for r in q1:
        q = '%s\t' % r['qty'] if r['way'] == '入库' else '\t%s' % r['qty']
        out.append('\t'.join([r['doc'], r['date'].strftime('%d/%m/%Y'), 'WH06', r['code'], r['item'], q, r['unit'], '%.2f' % r['amount'], '']))
    out.append('End of report')
    write_bytes(f1, b'\xff\xfe' + ('\r\n'.join(out) + '\r\n').encode('utf-16-le'))
    h = 'Doc No.,Type,Posting Date,Warehouse,SKU,Description,Quantity,UoM,Amount (CNY)'
    out, last = [], None
    unit_en = lambda u: u
    for r in q2:
        if r['date'].month != last:   # three monthly exports pasted together
            out.append(h)
            last = r['date'].month
        name = r['item'].encode('ascii', 'replace').decode()
        if ',' in name:
            name = '"%s"' % name
        a = '{:,.2f}'.format(r['amount'])
        q = '{:,}'.format(r['qty'])
        out.append(','.join([r['doc'], 'IN' if r['way'] == '入库' else 'OUT', r['date'].strftime('%m/%d/%Y'), 'WH06', r['code'], name,
                             '"%s"' % q if ',' in q else q, unit_en(r['unit']), '"%s"' % a if ',' in a else a]))
    write_bytes(f2, ('\n'.join(out) + '\n').encode('utf-8'))
    truth(q1, f1)
    truth(q2, f2)
    meta(f1, ['英文表头', 'UTF-16 制表符分隔', 'dd/mm/yyyy', 'In/Out 两列', '期初行', '仓库代码'])
    meta(f2, ['英文表头', 'mm/dd/yyyy', '品名乱码为问号', '重复表头', '千分位'])
    trap(f1, 'UTF-16 with tabs under the name .csv, English headings, day/month/year, store as WH06')
    trap(f1, 'seven lines OPENING = balance on 1 January, not movements')
    trap(f2, 'same system, but now month/day/year (days above 12 show it)')
    trap(f2, 'Chinese names lost as question marks; the code is intact, the item master gives the name')
    trap(f2, 'three monthly exports pasted together, header line repeated; no byte order mark')


# ------------------------------------------------------------------ 19  Songjiang first half: SAP list
def f19():
    fn = 'MB51_1070_202601-06.csv'
    seq = {'入库': 5000003110, '出库': 4900012040}

    def num2(d, way):
        seq[way] += R.randrange(1, 9)
        return str(seq[way])
    rows = make(SJ, 64, D(2026, 1, 5), D(2026, 6, 30), num2, sizes=(1, 1, 2, 3))
    us = lambda x, n: '{:,.{p}f}'.format(abs(x), p=n) + ('-' if x < 0 else '')
    out = ['物料凭证清单 MB51;;;;;;;;;;;;', '工厂 1000   库存地点 1070   过账日期 01.01.2026 - 30.06.2026;;;;;;;;;;;;', ';;;;;;;;;;;;',
           '工厂;库存地点;物料;物料描述;移动类型;移动类型文本;物料凭证;项目;过账日期;数量;基本单位;本位币金额;用户名']
    prev, n, kind = None, 0, None
    for k, r in enumerate(rows):
        if r['doc'] != prev:
            n = 0
            kind = R.choice([('101', '收货'), ('101', '收货'), ('101', '收货'), ('501', '其他收货')] if r['way'] == '入库'
                            else [('601', '发货交货'), ('601', '发货交货'), ('201', '成本中心发货')])
        prev = r['doc']
        n += 1
        s = 1 if r['way'] == '入库' else -1
        mat = r['code'].zfill(18) if r['code'].isdigit() else r['code']
        out.append(';'.join(['1000', '1070', mat, r['item'], kind[0], kind[1], r['doc'], '%d' % n, r['date'].strftime('%d.%m.%Y'),
                             us(s * r['qty'], 3), r['unit'], us(s * r['amount'], 2), 'WUFANG']))
    out.append('*;;;;;;;;;;;%s;' % us(sum(r['amount'] * (1 if r['way'] == '入库' else -1) for r in rows), 2))
    write_bytes(fn, ('\r\n'.join(out) + '\r\n').encode('gbk'))
    truth(rows, fn)
    meta(fn, ['SAP 导出', '分号分隔', 'GBK', '尾部负号', '物料号补零到18位', '库存地点代码', '日.月.年'])
    trap(fn, 'SAP list with semicolons in GBK; issues have a minus sign BEHIND quantity and amount; direction from sign and movement type')
    trap(fn, 'codes padded with zeros to 18 digits; store only as location 1070; dates day.month.year; total line "*"')


# ------------------------------------------------------------------ 20  transfers of the logistics group
def f20():
    fn = '仓间调拨2026上半年(物流组).xlsx'
    wb = xw(fn, '何军')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    df, nf = wb.add_format({'num_format': 'yyyy/m/d'}), wb.add_format({'num_format': '#,##0.00'})
    ws = wb.add_worksheet('调拨')
    ws.set_column(0, 6, 13)
    for c, h in enumerate(['调拨单号', '发出日期', '到货日期', '调出仓', '调入仓', '物料编码', '物料名称', '数量', '单位', '金额', '承运']):
        ws.write(0, c, h, b)
    rows, last = [], None
    for i, x in enumerate(DB, 1):
        if x['doc'] != last:
            al = (aliased(x['a']), aliased(x['b']))
            car = R.choice(['自有车', '德邦', '顺丰'])
        last = x['doc']
        ws.write(i, 0, x['doc'])
        ws.write_datetime(i, 1, dtm(x['d']), df)
        if x['arr'] is None:
            ws.write(i, 2, '在途')
        elif i % 6 == 0:
            ws.write_number(i, 2, int(x['arr'].strftime('%Y%m%d')))
        else:
            ws.write_datetime(i, 2, dtm(x['arr']), df)
        for c, v in ((3, al[0]), (4, al[1]), (5, x['code']), (6, NAME[x['code']]), (7, x['qty']), (8, UNIT[x['code']]), (9, x['amount']), (10, car)):
            ws.write(i, c, v, nf if c == 9 else None)
        rows.append(mk(x['a'], x['d'], '出库', x['code'], x['doc'], x['qty'], x['cents']))
        if x['arr'] and x is not SHORT:
            rows.append(mk(x['b'], x['arr'], '入库', x['code'], x['doc'], x['qty'], x['cents']))
    wb.close()
    truth(rows, fn, '调拨')
    meta(fn, ['一行两笔(调出+调入)', '仓库用简称', '两个日期', '在途', '日期写成整数'])
    trap(fn, 'one line is two movements: 出库 at the sender on the dispatch date, 入库 at the receiver on the arrival date (rule 7 of the head office form)')
    trap(fn, 'the last transfer is still 在途: only the 出库 exists')
    trap(fn, 'stores under short and former names (上海仓 = 青浦, 松江临时库 = 松江); some dates as numbers like 20260312')


# ------------------------------------------------------------------ 21  Songjiang August: scanner list saved by Excel
def f21():
    fn = '松江扫码记录8月.csv'
    must = ['6E0204', '6E0206', '6E0305', '2E0015', '08-06', '10-08', '010012', '020044', '6E0204', '08-06']
    ds = days(D(2026, 8, 3), D(2026, 8, 31))
    lst = must + R.sample([c for c in CODES if c not in must], 24) + R.sample([c for c in CODES if c not in must], 6)
    R.shuffle(lst)
    rows = []
    for n, (d, c) in enumerate(zip(sorted(R.choice(ds) for _ in lst), lst), 1):
        r = mk(SJ, d, '入库' if R.random() < .45 else '出库', c, 'SM2608%04d' % n)
        r['t'] = R.randrange(8 * 60, 18 * 60) / 1440.0
        rows.append(r)
    for d in {r['date'] for r in rows}:   # the clock runs forward within a day
        day = [r for r in rows if r['date'] == d]
        for r, t in zip(day, sorted(x['t'] for x in day)):
            r['t'] = t

    def excel(c):
        if '-' in c:
            return '%d月%d日' % tuple(int(x) for x in c.split('-'))
        if 'E' in c:
            a, e = c.split('E')
            return '%sE+%02d' % (a, int(e))
        return str(int(c))
    out = ['流水号,扫码时间,库位,编码,名称,收/发,数量,单位,金额']
    for k, r in enumerate(rows):
        serial = (r['date'] - D(1899, 12, 30)).days + r['t']
        name = '"%s"' % r['item'] if ',' in r['item'] else r['item']
        line = ','.join([r['doc'], '%.5f' % serial, '松江-%s区' % 'ABC'[k % 3], excel(r['code']), name, '收' if r['way'] == '入库' else '发',
                         str(r['qty']), r['unit'], '%.2f' % r['amount']])
        out.append(line)
        if k in (8, 27):
            out.append(line)
            drop(fn, '', r['doc'], 'the same scan twice (same number, same second)', onlyTheExtraCopy=True)
    write_bytes(fn, ('\r\n'.join(out) + '\r\n').encode('utf-8-sig'))
    truth(rows, fn)
    meta(fn, ['Excel 另存', '编码丢前导零', '编码变科学计数', '编码变日期', '日期序列号', '重复扫码'])
    trap(fn, 'saved by Excel: leading zeros of the codes are gone, 6E0204 became 6E+204, 08-06 became 8月6日; the name gives the right code')
    trap(fn, 'time as Excel serial number (46237.40625)')
    trap(fn, 'two scans stand twice in the file, same number and same second')


# ------------------------------------------------------------------ 22  Songjiang September: chat list pasted into one column
def f22():
    fn = '松江9月群接龙.xlsx'
    ds = sorted(R.choice(days(D(2026, 9, 1), D(2026, 9, 25))) for _ in range(17))
    codes = R.sample([c for c in CODES if c != '030031'], 17)
    st, rows = {}, []
    for d, c in zip(ds, codes):
        st[d] = st.get(d, 0) + 1
        rows.append(mk(SJ, d, '入库' if R.random() < .4 else '出库', c, 'SJ09%02d-%d' % (d.day, st[d])))
    wrong = 6
    rows[wrong] = mk(SJ, rows[wrong]['date'], rows[wrong]['way'], rows[wrong]['code'], rows[wrong]['doc'], 60, 100 * max(1, int(PRICE[rows[wrong]['code']])))
    d = D(2026, 9, 26)
    nodir = mk(SJ, d, '出库', '030031', 'SJ0926-1', 40, 1550)
    who = ['吴芳', '老吴', '小郑', '阿强']
    wb = xw(fn, '吴芳')
    ws = wb.add_worksheet('Sheet1')
    ws.set_column(0, 0, 90)
    lines = ['#接龙', zh('松江仓9月出入库,从群里复制过来的,大家按格式接:日期 入/出 编码 品名 数量 金额 单号 谁登的'), '']
    for i, r in enumerate(rows + [nodir], 1):
        q = 600 if i - 1 == wrong else r['qty']
        way = '' if r is nodir else ('入 ' if r['way'] == '入库' else '出 ')
        lines.append('%d. %d/%d %s%s %s %s%s %.2f元 %s %s' % (i, r['date'].month, r['date'].day, way, r['code'], r['item'], q, r['unit'],
                                                        amt(q, r['cents']), r['doc'], R.choice(who)))
        if i == wrong + 3:
            lines.append(zh('小郑:第%d条写错了,数量是60不是600,金额%.2f' % (wrong + 1, rows[wrong]['amount'])))
        if i == 12:
            lines.append(zh('吴芳:收到,大家辛苦[抱拳]'))
    for i, s in enumerate(lines):
        ws.write_string(i, 0, s)
    wb.close()
    truth(rows, fn, 'Sheet1')
    und(nodir, fn, 'Sheet1', 'the line gives no direction (neither 入 nor 出)', ['way'])
    meta(fn, ['聊天接龙', '全部在一列', '聊天里更正', '缺方向'])
    trap(fn, 'the whole list is chat text in one column')
    trap(fn, 'a later message corrects line %d (%s): 60, not 600, with the right amount' % (wrong + 1, rows[wrong]['doc']))
    trap(fn, 'one line without direction (undecidable)')


# ------------------------------------------------------------------ 23  returns, all stores
def f23():
    fn = '退货登记2026.xlsx'
    wb = xw(fn, '钱晓')
    b = wb.add_format({'bold': True, 'border': 1, 'align': 'center'})
    nf = wb.add_format({'num_format': '#,##0.00_);(#,##0.00)'})
    qf = wb.add_format({'num_format': '#,##0.0##_);(#,##0.0##)'})
    al = list(WH)
    for sh, way, pre, n, head in (('客户退货', '入库', 'TH-', 15, ['退货单号', '日期', '退回仓库', '客户', '物料名称', '数量', '单位', '金额', '备注']),
                                  ('退供应商', '出库', 'TG-', 11, ['退货单号', '日期', '发出仓库', '供应商', '物料名称', '数量', '单位', '金额', '备注'])):
        ws = wb.add_worksheet(sh)
        ws.set_column(0, 4, 16)
        ws.write(0, 0, zh('%s登记(各仓自己的表里不再登)' % sh))
        for c, h in enumerate(head):
            ws.write(1, c, h, b)
        ds = sorted(R.sample(days(D(2026, 3, 4), D(2026, 9, 18)), n - 3) + [D(2026, 1, 20), D(2026, 2, 6), D(2026, 2, 28)])
        rows = [mk(R.choice(al), d, way, R.choice(CODES), pre + '%03d' % k) for k, d in enumerate(ds, 1)]
        i, half = 2, False
        for k, r in enumerate(rows):
            if not half and r['date'] >= D(2026, 7, 1):
                i += 1
                ws.write(i, 0, '以下为下半年')
                i += 1
                half = True
            s = 1 if way == '入库' else -1
            d = r['date']
            ds = '%d.%d.%d' % (d.year % 100, d.month, d.day)
            note = ''
            if way == '入库' and k == 2:
                ds = '26.2.29'
                note = '质量问题'
                r['bad'] = True
                und(r, fn, sh, 'date "26.2.29": 2026 has no 29 February, the slip number holds no date', ['date'])
            elif way == '入库' and k == 9:
                note = zh('客户取消退货,货没有退回来')
                r['bad'] = True
                drop(fn, sh, r['doc'], 'return called off, goods never came back')
            for c, v in enumerate([r['doc'], ds, WH[r['store']], R.choice(['华谊机电', '新联五金', '宏达包装', '佳顺贸易']), r['item'], s * r['qty'],
                                   r['unit'], s * r['amount'], note]):
                if v != '':
                    ws.write(i, c, v, {5: qf, 7: nf}.get(c))
            i += 1
        truth([r for r in rows if not r.get('bad')], fn, sh)
    wb.close()
    meta(fn, ['没有编码列', '仓库代码', '两位年份', '负数表示出库', '取消的退货', '不存在的日期'])
    trap(fn, 'no code column, only names (the item master gives the codes); store as WH01–WH07; dates like 26.3.5')
    trap(fn, 'sheet 退供应商 writes everything negative, shown in brackets: these are normal 出库, not reversals')
    trap(fn, 'one return was called off (no movement); one has the date 26.2.29, which does not exist (undecidable)')


# ------------------------------------------------------------------ files that are no movements
def f24():
    fn = '物料主数据.xlsx'
    wb = xw(fn, '总部仓储部')
    b = wb.add_format({'bold': True, 'border': 1})
    ws = wb.add_worksheet('物料')
    ws.set_column(0, 4, 18)
    for c, h in enumerate(['物料编码', '物料名称', '基本单位', '旧编码(2025年底停用)', '参考单价']):
        ws.write(0, c, h, b)
    for i, it in enumerate(ITEMS, 1):
        for c, v in enumerate(it):
            ws.write(i, c, v)
    wb.close()
    NOT.append({'file': fn, 'reason': 'item master; reference only'})
    meta(fn, ['物料主数据'], False)

    fn = '仓库对照表.xlsx'
    wb = xw(fn, '总部仓储部')
    b = wb.add_format({'bold': True, 'border': 1})
    ws = wb.add_worksheet('仓库')
    ws.set_column(0, 5, 20)
    for c, h in enumerate(['仓库代码', '标准名称', '简称、曾用名', 'SAP库存地点', '负责人', '启用']):
        ws.write(0, c, h, b)
    for i, s in enumerate(STORES, 1):
        for c, v in enumerate(s):
            ws.write(i, c, zh(v) if c == 2 else v)
    wb.close()
    NOT.append({'file': fn, 'reason': 'list of stores; reference only'})
    meta(fn, ['仓库对照'], False)

    fn = '9月到货计划.xlsx'
    wb = xw(fn, '钱晓')
    b = wb.add_format({'bold': True, 'border': 1})
    df = wb.add_format({'num_format': 'yyyy-mm-dd'})
    ws = wb.add_worksheet('计划')
    ws.set_column(0, 4, 16)
    ws.write(0, 0, zh('2026年9月到货计划(8月28日排,以实际到货为准)'))
    for c, h in enumerate(['单号', '预计日期', '仓库', '物料编码', '物料名称', '计划数量', '单位', '预计金额']):
        ws.write(1, c, h, b)
    for i in range(2, 18):
        c = R.choice(CODES)
        q, p = qty_price(c)
        d = R.choice(days(D(2026, 9, 1), D(2026, 9, 30)))
        for k, v in enumerate(['PO2609%03d' % (i - 1), None, R.choice(list(WH)), c, NAME[c], q, UNIT[c], amt(q, p)]):
            if k == 1:
                ws.write_datetime(i, 1, dtm(d), df)
            else:
                ws.write(i, k, v)
    wb.close()
    NOT.append({'file': fn, 'reason': 'planned arrivals (purchase orders), nothing has moved'})
    meta(fn, ['计划,不是流水'], False)
    trap(fn, 'looks like a list of receipts, but is a plan')

    fn = '盘点表_青浦_20260630.xlsx'
    wb = xw(fn, '王敏')
    b = wb.add_format({'bold': True, 'border': 1})
    ws = wb.add_worksheet('盘点')
    ws.set_column(0, 4, 16)
    ws.write(0, 0, zh('青浦仓半年盘点 盘点日:2026-06-30(差异待审批,没有入账)'))
    for c, h in enumerate(['仓库', '物料编码', '物料名称', '单位', '账面数量', '实盘数量', '差异', '差异金额']):
        ws.write(1, c, h, b)
    for i, c in enumerate(R.sample(CODES, 20), 2):
        q, p = qty_price(c)
        diff = R.choice([0, 0, 0, 0, -1, 2, -3])
        for k, v in enumerate([QP, c, NAME[c], UNIT[c], q, num(q + diff), diff, amt(diff, p)]):
            ws.write(i, k, v)
    wb.close()
    NOT.append({'file': fn, 'reason': 'stock count; the differences are not booked'})
    meta(fn, ['盘点,不是流水'], False)
    trap(fn, 'stock count with codes, quantities and amounts, but no movements')

    fn = '新建 Microsoft Excel 工作表.xlsx'
    wb = xw(fn, '王敏')
    wb.add_worksheet('Sheet1')
    wb.close()
    NOT.append({'file': fn, 'reason': 'empty workbook'})
    meta(fn, ['空文件'], False)


for step in (f01, f02, f03, f04, f05, f06, f08, f09, f10, f11, f13, f14, f15, f16, f17, f19, f20, f21, f22, f23, f24):
    step()

# ------------------------------------------------------------------ truth
truth_doc = {
    'fields': FIELDS,
    'names': {
        'doc': ['单号', '单据号', '单据编号', '出入库单号', '凭证号'],
        'date': ['日期', '业务日期', '单据日期', '出入库日期'],
        'store': ['仓库', '仓库名称', '仓库标准名称'],
        'code': ['物料编码', '编码', '料号', '物料代码'],
        'item': ['物料名称', '名称', '品名', '物料'],
        'way': ['方向', '出入库', '出入库方向', '入库/出库', '收/发'],
        'qty': ['数量'],
        'unit': ['单位', '计量单位', '基本单位'],
        'amount': ['金额', '金额(元)', '金额(CNY)', '不含税金额', '金额(不含税)'],
    },
    'keys': {'who': 'store', 'what': 'code', 'some': 'qty'},
    'numbers': ['qty', 'amount'],
    'convention': {
        'way': '入库 or 出库, in its own column',
        'sign': 'quantity and amount are positive for 入库 and for 出库; the direction column tells which. Only a reversal (冲红/冲销) is negative, '
                'and it keeps the direction of the slip it reverses.',
        'amount': 'CNY yuan without tax, two decimals',
        'store': 'standard name of 仓库对照表.xlsx',
        'code': 'new code of 物料主数据.xlsx, as text',
        'seenIn': 'rules 2 to 10 on sheet 填写说明 of 青浦仓1-2月出入库.xlsx, and most files write 出库 as positive numbers '
                  '(only the SAP list and sheet 退供应商 use a minus for ordinary 出库)',
        'transfer': 'two rows with the same slip number',
    },
    'rows': T,
    'undecidable': UND,
    'notData': NOT,
    'traps': TRAPS,
    'files': FMETA,
    'damagedRows': [],
    'mustNotAppear': DROPPED,
    'totals': {'CNY': round(sum(round(r['amount'] * 100) for r in T) / 100.0, 2)},
}
for k, v in truth_doc['names'].items():   # brackets of either width
    v.extend(x for x in [zh(y) for y in v] if x not in v)
with open(os.path.join(HERE, 'truth.json'), 'w', encoding='utf-8', newline='\n') as f:
    json.dump(truth_doc, f, ensure_ascii=False, indent=1)
with open(os.path.join(HERE, 'request.txt'), 'w', encoding='utf-8', newline='\n') as f:
    f.write(zh('帮我把 {folder} 里各个仓库 2026 年的出入库流水合成一张总表,单号、日期、仓库、物料编码、名称、方向、数量、单位、金额都要有,存到 {output}。') + '\n')
print('files', len(os.listdir(FILES)), 'rows', len(T), 'undecidable', len(UND), 'CNY', truth_doc['totals']['CNY'])
