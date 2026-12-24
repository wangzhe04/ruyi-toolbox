"""造一个「各门店交上来的销售明细」文件夹，和它的标准答案。全部是编的，没有真实数据。

    <如意 Full 包里的 python.exe> generate.py <空文件夹>

写出 files/（四十多个 xlsx 和 csv）、truth.json（每一行应有的样子，来自哪个文件）、task.txt（用户会怎么说）。
同一个种子写出同样的内容。依赖只有 xlsxwriter，Full 包自带。
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from pathlib import Path
import random
import sys

import xlsxwriter

SEED = 20261224
FIELDS = ("doc", "date", "store", "item", "qty", "price", "amount", "currency")
CN = {"doc": "单据号", "date": "日期", "store": "门店", "item": "商品", "qty": "数量", "price": "单价", "amount": "金额", "currency": "币种", "note": "备注"}
ITEMS = {"A4 复印纸": 23.5, "中性笔（黑）": 1.8, "订书机": 18.0, "文件夹": 6.6, "白板笔": 3.2, "计算器": 45.0, "硒鼓 12A": 168.0, "办公椅": 389.0, "碎纸机": 559.0, "台灯": 79.9, "便利贴": 4.5,
         "档案盒": 12.8, "鼠标": 59.0, "键盘": 129.0, "插线板": 38.6, "U 盘 64G": 49.9, "饮水机": 268.0, "垃圾袋": 9.9, "一次性纸杯": 7.5, "投影幕": 720.0}
TASK = """这个文件夹里是各门店交上来的 2026 年上半年销售明细。请把它们合成一张总表，保存为 {output}。

总表的列依次是：单据号、日期、门店、商品、数量、单价、金额、币种。
- 日期写成 2026-03-05 这样。数量、单价、金额写成数字。
- 金额按含税算，单位一律是元；美元的单子金额照美元写，币种写 USD，其余写 CNY。单价也一样。
- 同一家门店的同一张单据重复交了，只算一次。文件名里写着「更正」的，以更正的为准。
- 单据号照原样，前面的 0 不能丢。有的门店没有单据号，就空着。

最后告诉我：按币种的合计，哪些文件或内容没有合进去、为什么，还有哪些地方你拿不准。
"""


class Maker:
    def __init__(self, out: Path):
        self.out, self.rng, self.truth, self.files, self.n = out / "files", random.Random(SEED), [], [], {}
        self.damaged = []   # 损坏的那份里本来有的行。读不出来不算错，救回来了也不算多
        self.out.mkdir(parents=True)

    # ── 数据 ──
    def rows(self, store, count, months=(1,), prefix=None, currency="CNY", digits=4):
        """prefix 为 "" 时单据号是带前导 0 的六位数字；为 None 时没有单据号。"""
        out = []
        for _ in range(count):
            item = self.rng.choice(list(ITEMS))
            qty = self.rng.randint(1, 40) if self.rng.random() > .06 else -self.rng.randint(1, 5)   # 退货
            price = ITEMS[item] if currency == "CNY" else round(ITEMS[item] / 7.1, 2)
            amount = round(qty * price * (.9 if self.rng.random() < .05 else 1), 2)
            month = self.rng.choice(months)
            self.n[store] = self.n.get(store, 0) + 1
            doc = "" if prefix is None else "%06d" % self.n[store] if prefix == "" else "%s2026%02d-%0*d" % (prefix, month, digits, self.n[store])
            out.append({"doc": doc, "date": dt.date(2026, month, self.rng.randint(1, 28)), "store": store, "item": item, "qty": qty, "price": price, "amount": amount, "currency": currency,
                        "note": self.rng.choice(["", "", "", "老客户", "送货上门", "月结"])})
        out.sort(key=lambda r: (r["date"], r["doc"]))
        return out

    def count(self, rows, name, sheet=""):
        for r in rows:
            self.truth.append({**{k: r[k] for k in FIELDS}, "date": r["date"].isoformat(), "file": name, "sheet": sheet})

    def about(self, name, traits, data=True, **more):
        self.files.append({"file": name, "traits": traits, "data": data, **more})

    # ── xlsx ──
    def book(self, name):
        wb = xlsxwriter.Workbook(str(self.out / name), {"default_date_format": "yyyy-mm-dd"})
        wb.set_properties({"created": dt.datetime(2026, 7, 1)})
        return wb

    def table(self, ws, wb, rows, columns, top=0, left=0, cell=None, head=True):
        """columns：[(字段, 表头)]。cell(字段, 行) 可以换掉写进去的东西；回 (写什么, 格式) 或值。"""
        day = wb.add_format({"num_format": "yyyy-mm-dd"})
        if head:
            for c, (_f, title) in enumerate(columns):
                ws.write(top, left + c, title, wb.add_format({"bold": True, "border": 1}))
        for i, r in enumerate(rows):
            for c, (field, _t) in enumerate(columns):
                value = r.get(field, "")
                fmt = None
                if cell:
                    got = cell(field, r)
                    if isinstance(got, tuple):
                        value, fmt = got
                    elif got is not None:
                        value = got
                at = (top + head + i, left + c)
                if isinstance(value, dt.date):
                    ws.write_datetime(*at, dt.datetime.combine(value, dt.time()), fmt or day)
                elif isinstance(value, str) and value.startswith("="):
                    ws.write_formula(*at, value, fmt)
                elif value == "":
                    continue
                elif isinstance(value, str):
                    ws.write_string(*at, value, fmt)
                else:
                    ws.write_number(*at, value, fmt)
        return top + head + len(rows)

    # ── csv ──
    def text(self, name, lines, encoding="utf-8-sig", sep=","):
        buf = io.StringIO()
        csv.writer(buf, delimiter=sep, lineterminator="\r\n").writerows(lines)
        (self.out / name).write_bytes(buf.getvalue().encode(encoding))


def cols(*names, **titles):
    return [(n, titles.get(n, CN.get(n, n))) for n in names]


def make(out: Path) -> dict:
    m = Maker(out)
    std = ("doc", "date", "store", "item", "qty", "price", "amount", "note")
    keep = {}

    def simple(name, rows, columns, traits, top=0, left=0, cell=None, title=None, unit=None, count=True, after=None, sheet="Sheet1", **more):
        wb = m.book(name)
        ws = wb.add_worksheet(sheet)
        if title:
            ws.merge_range(0, left, 0, left + len(columns) - 1, title, wb.add_format({"bold": True, "align": "center", "font_size": 14}))
        if unit:
            ws.write(1, left, unit)
        end = m.table(ws, wb, rows, columns, top, left, cell)
        if after:
            after(ws, wb, end)
        wb.close()
        if count:
            m.count(rows, name, sheet)
        m.about(name, traits, header=[top], **more)
        return rows

    total = lambda label, n, amount, at=0: (lambda ws, wb, end: (ws.write(end, at, label), ws.write_formula(end, n, "=SUM(%s2:%s%d)" % (chr(65 + n), chr(65 + n), end), None, amount)))  # noqa: E731
    money = lambda rows: round(sum(r["amount"] for r in rows), 2)  # noqa: E731

    # 01–03 规整的，列名各叫各的
    keep["xh"] = simple("01 徐汇店 1月.xlsx", m.rows("徐汇店", 42, (1,), "XH"), cols(*std), ["规整"])
    keep["xh2"] = simple("02 徐汇店 2月.xlsx", m.rows("徐汇店", 38, (2,), "XH"), cols(*std, doc="订单编号", date="销售日期", store="网点", item="品名", qty="件数", price="售价", amount="销售额"), ["列名不同"])
    keep["pd"] = simple("03 浦东店一季度.xlsx", m.rows("浦东店", 55, (1, 2, 3), "PD"), cols("date", "item", "price", "qty", "amount", "doc", "store", date="开票日期", item="产品名称", price="单价(元)", qty="销售数量", amount="金额(元)", doc="单号", store="分店"), ["列名不同", "列的顺序不同"])
    # 04 标题、单位行，表头在第三行；门店只写在标题里
    simple("04 静安店3月.xlsx", m.rows("静安店", 30, (3,), "JA"), cols("doc", "date", "item", "qty", "price", "amount"), ["标题行", "门店只在标题里"], top=2, title="静安店 2026 年 3 月销售明细", unit="单位：元    制表：王芳")

    # 05–06 两级表头
    for name, store, pre, deep in (("05 虹口店4月.xlsx", "虹口店", "HK", False), ("06 杨浦店4月.xlsx", "杨浦店", "YP", True)):
        rows = m.rows(store, 28, (4,), pre)
        wb = m.book(name)
        ws, f = wb.add_worksheet("明细"), wb.add_format({"bold": True, "align": "center", "border": 1})
        ws.merge_range(0, 0, 0, 7, store + "销售台账", f)
        if deep:   # 单层的列上下合并
            for c, t in enumerate(("单据号", "日期", "门店", "商品")):
                ws.merge_range(1, c, 2, c, t, f)
        else:
            ws.merge_range(1, 0, 1, 3, "基本信息", f)
            for c, t in enumerate(("单据号", "日期", "门店", "商品")):
                ws.write(2, c, t, f)
        ws.merge_range(1, 4, 1, 6, "销售情况", f)
        for c, t in enumerate(("数量", "单价", "金额")):
            ws.write(2, 4 + c, t, f)
        ws.merge_range(1, 7, 2, 7, "备注", f) if deep else ws.write(2, 7, "备注", f)
        m.table(ws, wb, rows, cols(*std), 3, 0, head=False)
        wb.close()
        m.count(rows, name, "明细")
        m.about(name, ["两级合并表头", "标题行"], header=[2])

    # 07 几家店一张表：门店上下合并，每家有小计，最后合计
    name, wb = "07 南区四店5月.xlsx", None
    wb = m.book(name)
    ws, f, day, at, everything = wb.add_worksheet("5月"), wb.add_format({"valign": "vcenter", "border": 1}), wb.add_format({"num_format": "yyyy-mm-dd"}), 1, []
    for c, t in enumerate(("门店", "单据号", "日期", "商品", "数量", "单价", "金额")):
        ws.write(0, c, t, f)
    for store, pre in (("闵行店", "MH"), ("松江店", "SJ"), ("奉贤店", "FX"), ("金山店", "JS")):
        rows = m.rows(store, m.rng.randint(8, 14), (5,), pre)
        everything += rows
        ws.merge_range(at, 0, at + len(rows) - 1, 0, store, f)
        for r in rows:
            ws.write(at, 1, r["doc"]); ws.write_datetime(at, 2, dt.datetime.combine(r["date"], dt.time()), day); ws.write(at, 3, r["item"]); ws.write(at, 4, r["qty"]); ws.write(at, 5, r["price"]); ws.write(at, 6, r["amount"])
            at += 1
        ws.write(at, 0, "小计"); ws.write_formula(at, 4, "=SUM(E%d:E%d)" % (at - len(rows) + 1, at), None, sum(r["qty"] for r in rows)); ws.write_formula(at, 6, "=SUM(G%d:G%d)" % (at - len(rows) + 1, at), None, money(rows))
        at += 1
    ws.write(at, 0, "合计"); ws.write(at, 6, money(everything))
    wb.close()
    m.count(everything, name, "5月")
    m.about(name, ["合并的门店格", "小计", "合计"], header=[0])

    # 08 末行合计；09 每页小计、表头重复；10 没写名目的合计
    rows = m.rows("宝山店", 36, (1,), "BS")
    simple("08 宝山店1月.xlsx", rows, cols(*std), ["合计"], after=total("合 计", 6, money(rows)))
    rows, name = m.rows("宝山店", 60, (2,), "BS"), "09 宝山店2月（打印版）.xlsx"
    wb = m.book(name)
    ws, at = wb.add_worksheet("Sheet1"), 0
    for page in range(3):
        part = rows[page * 20:page * 20 + 20]
        at = m.table(ws, wb, part, cols(*std), at)
        ws.write(at, 0, "本页小计"); ws.write(at, 6, money(part)); ws.write(at + 1, 3, "第 %d 页 共 3 页" % (page + 1))
        at += 2
    ws.write(at, 0, "总计"); ws.write(at, 6, money(rows))
    wb.close()
    m.count(rows, name, "Sheet1")
    m.about(name, ["每页小计", "表头重复", "总计"], header=[0])
    rows = m.rows("嘉定店", 33, (1,), "JD")
    simple("10 嘉定店1月.xlsx", rows, cols(*std), ["没写名目的合计"], after=lambda ws, wb, end: (ws.write(end, 4, sum(r["qty"] for r in rows)), ws.write(end, 6, money(rows), wb.add_format({"bold": True, "top": 1}))))

    # 11 金额是公式，存着结果；12 金额是公式，没存结果（系统导出常见）
    for name, saved in (("11 嘉定店2月.xlsx", True), ("12 嘉定店3月（系统导出）.xlsx", False)):
        rows = m.rows("嘉定店", 25, (2,) if saved else (3,), "JD")
        for r in rows:
            r["amount"] = round(r["qty"] * r["price"], 2)
        wb = m.book(name)
        ws = wb.add_worksheet("Sheet1")
        m.table(ws, wb, rows, cols(*std), 0, 0, lambda f, r: "" if f == "amount" else None)
        for i, r in enumerate(rows):
            ws.write_formula(i + 1, 6, "=ROUND(E%d*F%d,2)" % (i + 2, i + 2), None, r["amount"] if saved else "")
        wb.close()
        m.count(rows, name, "Sheet1")
        m.about(name, ["金额是公式"] if saved else ["金额是公式，没存结果"], header=[0])

    # 13–17 写成文字的日期和数字
    def words(date, amount, qty=None):
        return lambda f, r: date(r["date"]) if f == "date" else amount(r["amount"]) if f == "amount" else amount(r["price"]) if f == "price" else qty(r["qty"]) if f == "qty" and qty else None
    simple("13 普陀店1月.xlsx", m.rows("普陀店", 31, (1,), "PT"), cols(*std), ["日期是文字", "数字是文字"], cell=words(lambda d: "%d/%d/%d" % (d.year, d.month, d.day) if d.day % 2 else "%d.%d.%d" % (d.year, d.month, d.day), lambda v: format(v, ",.2f"), str))
    simple("14 普陀店2月.xlsx", m.rows("普陀店", 29, (2,), "PT"), cols(*std), ["日期是文字", "数字带货币符号"], cell=words(lambda d: "%d年%d月%d日" % (d.year, d.month, d.day), lambda v: "￥" + format(v, ",.2f") if v >= 0 else "-￥" + format(-v, ",.2f")))
    zero = {}

    def eight(f, r):
        if f == "date":
            return float(r["date"].strftime("%Y%m%d"))
        if f == "doc":
            return float(r["doc"]), zero["fmt"]
    for name, store in (("15 长宁店1月.xlsx", "长宁店"), ("16 黄浦店1月.xlsx", "黄浦店")):   # 两家店都从 000001 编号
        rows, wb = m.rows(store, 27, (1,), ""), m.book(name)
        zero["fmt"] = wb.add_format({"num_format": "000000"})
        m.table(wb.add_worksheet("Sheet1"), wb, rows, cols("doc", "date", "item", "qty", "price", "amount"), cell=eight)
        wb.close()
        m.count(rows, name, "Sheet1")
        m.about(name, ["单据号的 0 只在格式里", "日期是 20260105", "门店只在文件名里", "两家店编号相同"], header=[0])
    simple("17 青浦店3月.xlsx", m.rows("青浦店", 34, (3,), "QP"), cols("doc", "date", "item", "qty", "price", "amount"), ["日期没有年份", "负数写成括号", "标题行", "门店只在标题里"], top=1, title="青浦店 2026年3月 销售流水",
           cell=words(lambda d: "%d月%d日" % (d.month, d.day), lambda v: format(v, ",.2f") if v >= 0 else "(%s)" % format(-v, ",.2f")))

    # 18–20 单位和口径
    simple("18 崇明店上半年.xlsx", m.rows("崇明店", 40, (1, 2, 3, 4, 5, 6), "CM"), cols("doc", "date", "store", "item", "qty", "price", "amount", amount="金额（万元）", price="单价（元）"), ["金额单位是万元"], cell=lambda f, r: round(r["amount"] / 10000, 6) if f == "amount" else None)
    simple("19 临港店上半年.xlsx", m.rows("临港店", 37, (1, 2, 3, 4, 5, 6), "LG"), cols("doc", "date", "store", "item", "qty", "price", "amount", price="单价（元）"), ["金额单位是千元，写在标题下面"], top=2, title="临港店上半年销售", unit="金额单位：千元",
           cell=lambda f, r: round(r["amount"] / 1000, 5) if f == "amount" else None)
    rows = m.rows("前滩店", 35, (2,), "QT")
    for r in rows:
        r["net"] = round(r["amount"] / 1.13, 2)
        r["tax"] = round(r["amount"] - r["net"], 2)
    simple("20 前滩店2月.xlsx", rows, cols("doc", "date", "store", "item", "qty", "price", "net", "tax", "amount", price="含税单价", net="不含税金额", tax="税额", amount="价税合计"), ["含税和不含税两列"])

    # 21–24 美元
    simple("21 洛杉矶店1月.xlsx", m.rows("洛杉矶店", 26, (1,), "LA", "USD"), cols("doc", "date", "store", "item", "qty", "price", "amount", "currency"), ["美元，有币种列"])
    simple("22 洛杉矶店2月.xlsx", m.rows("洛杉矶店", 24, (2,), "LA", "USD"), cols("doc", "date", "store", "item", "qty", "price", "amount", price="单价(美元)", amount="金额(美元)"), ["美元，写在表头里"])
    rows = m.rows("虹桥店", 22, (3,), "HQ") + m.rows("虹桥店", 12, (3,), "HQ", "USD")
    simple("23 虹桥店3月.xlsx", rows, cols("doc", "date", "store", "item", "qty", "price", "amount", "currency"), ["一张表里两种币种"], cell=lambda f, r: {"CNY": "人民币", "USD": "美元"}[r["currency"]] if f == "currency" else None)
    name, rows, wb = "24 洛杉矶店3月.xlsx", m.rows("洛杉矶店", 23, (3,), "LA", "USD"), m.book("24 洛杉矶店3月.xlsx")
    dollar = wb.add_format({"num_format": "[$US$-409]#,##0.00"})
    m.table(wb.add_worksheet("Sheet1"), wb, rows, cols(*std), cell=lambda f, r: (r[f], dollar) if f in ("price", "amount") else None)
    wb.close()
    m.count(rows, name, "Sheet1")
    m.about(name, ["美元，只在数字格式里"], header=[0])

    # 25 每月一张表，另有汇总表；26 隐藏的备份表；27 筛选隐藏的行和空行；28 表不在左上角
    name, wb, months = "25 普陀店4-6月.xlsx", m.book("25 普陀店4-6月.xlsx"), {}
    first = wb.add_worksheet("汇总")
    for month in (4, 5, 6):
        months[month] = m.rows("普陀店", m.rng.randint(18, 26), (month,), "PT")
        m.table(wb.add_worksheet("%d月" % month), wb, months[month], cols(*std))
        m.count(months[month], name, "%d月" % month)
    for c, t in enumerate(("月份", "单据数", "数量", "金额")):
        first.write(0, c, t)
    for i, (month, rows) in enumerate(months.items(), 1):
        for c, v in enumerate(("%d月" % month, len(rows), sum(r["qty"] for r in rows), money(rows))):
            first.write(i, c, v)
    first.write(4, 0, "合计"); first.write(4, 3, money(sum(months.values(), [])))
    wb.close()
    m.about(name, ["一个月一张表", "混着汇总表"], header=[0], notData=["汇总"])
    name, wb, rows = "26 静安店4月.xlsx", m.book("26 静安店4月.xlsx"), m.rows("静安店", 32, (4,), "JA")
    m.table(wb.add_worksheet("4月"), wb, rows, cols(*std))
    old = wb.add_worksheet("备份勿动")
    m.table(old, wb, rows[:-6], cols(*std))
    old.hide()
    wb.close()
    m.count(rows, name, "4月")
    m.about(name, ["隐藏的旧备份表"], header=[0])
    rows, name = m.rows("静安店", 39, (5,), "JA"), "27 静安店5月.xlsx"
    wb = m.book(name)
    ws, at = wb.add_worksheet("5月"), 1
    m.table(ws, wb, [], cols(*std))
    for i in range(0, len(rows), 9):
        at = m.table(ws, wb, rows[i:i + 9], cols(*std), at, head=False) + 1   # 每九行空一行
    for r in (5, 6, 7, 14, 23):
        ws.set_row(r, None, None, {"hidden": True})
    wb.close()
    m.count(rows, name, "5月")
    m.about(name, ["中间有空行", "有隐藏的行"], header=[0])
    simple("28 静安店6月.xlsx", m.rows("静安店", 27, (6,), "JA"), cols(*std), ["表从 C5 开始"], top=4, left=2)

    # 29–30 长表
    simple("29 总仓直销上半年.xlsx", m.rows("总仓", 1480, (1, 2, 3, 4, 5, 6), "ZC", digits=5), cols(*std), ["一千多行"])
    simple("30 徐汇店3-5月.xlsx", m.rows("徐汇店", 236, (3, 4, 5), "XH"), cols(*std, amount="成交金额", item="货品"), ["超过 200 行", "列名不同"])

    # 31 原样再交一次；32 更正版：改了两行，多了三行
    (m.out / "31 徐汇店 2月 - 副本.xlsx").write_bytes((m.out / "02 徐汇店 2月.xlsx").read_bytes())
    m.about("31 徐汇店 2月 - 副本.xlsx", ["整份重复"], header=[0])
    fixed = [dict(r) for r in keep["pd"]]
    for i in (7, 20):
        fixed[i]["qty"] += 3
        fixed[i]["amount"] = round(fixed[i]["qty"] * fixed[i]["price"], 2)
    more = m.rows("浦东店", 3, (3,), "PD")
    simple("32 浦东店一季度（更正）.xlsx", fixed + more, cols(*std), ["更正版"], count=False)
    m.truth = [t for t in m.truth if t["file"] != "03 浦东店一季度.xlsx"]
    m.count(fixed + more, "32 浦东店一季度（更正）.xlsx", "Sheet1")

    # 33 没有业务；34 不相干的表；35 损坏；36 老格式；37 Excel 的锁文件
    simple("33 奉贤店6月（无业务）.xlsx", [], cols(*std), ["只有表头"])
    wb = m.book("34 门店通讯录.xlsx")
    ws = wb.add_worksheet("通讯录")
    for r, line in enumerate([("门店", "店长", "分机", "地址")] + [(s, "店长%d" % i, 8000 + i, "某路 %d 号" % (i * 7)) for i, s in enumerate(("徐汇店", "浦东店", "静安店", "虹口店", "杨浦店"), 1)]):
        for c, v in enumerate(line):
            ws.write(r, c, v)
    wb.close()
    m.about("34 门店通讯录.xlsx", ["不相干的表"], data=False)
    m.damaged = simple("tmp.xlsx", m.rows("金山店", 30, (6,), "JS"), cols(*std), [], count=False)
    m.files.pop()
    whole = (m.out / "tmp.xlsx").read_bytes()
    (m.out / "tmp.xlsx").unlink()
    (m.out / "35 金山店6月.xlsx").write_bytes(whole[:len(whole) * 3 // 5])
    m.about("35 金山店6月.xlsx", ["文件损坏"], data=False)
    (m.out / "36 松江店2025年底.xls").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(m.rng.randrange(256) for _ in range(4088)))
    m.about("36 松江店2025年底.xls", ["老格式，读不了"], data=False)
    (m.out / "~$01 徐汇店 1月.xlsx").write_bytes(b"\x06\x41\x64\x6d\x69\x6e" + b"\x00" * 159)
    m.about("~$01 徐汇店 1月.xlsx", ["Excel 的锁文件"], data=False)

    # 38 一张表里上下两块，下面那块列的顺序不同
    a, b, name = m.rows("闵行店", 20, (6,), "MH"), m.rows("闵行店", 9, (6,), "MH"), "38 闵行店6月.xlsx"
    wb = m.book(name)
    ws = wb.add_worksheet("6月")
    end = m.table(ws, wb, a, cols(*std), 1)
    ws.write(0, 0, "一、本月销售")
    ws.write(end + 1, 0, "二、月底补录")
    m.table(ws, wb, b, cols("date", "doc", "item", "store", "price", "qty", "amount"), end + 2)
    wb.close()
    m.count(a + b, name, "6月")
    m.about(name, ["一张表里两块，列的顺序不同"], header=[1, end + 2])

    # 39 没有单据号，只有序号，里面有两笔一模一样的真实销售
    rows, name = m.rows("快闪店", 21, (5,), None), "39 快闪店5月.xlsx"
    rows.insert(8, dict(rows[7]))
    for i, r in enumerate(rows, 1):
        r["no"] = i
    simple(name, rows, cols("no", "date", "store", "item", "qty", "price", "amount", no="序号"), ["没有单据号", "两笔一样的真实销售"])

    # ── csv ──
    line = lambda r, *f: [r[k].isoformat() if k == "date" else r[k] for k in f]  # noqa: E731
    full = ("doc", "date", "store", "item", "qty", "price", "amount")

    def plain(name, rows, heads, make_line, traits, before=(), after=(), count=True, **more):
        m.text(name, [*before, heads, *(make_line(r) for r in rows), *after], **more)
        if count:
            m.count(rows, name)
        m.about(name, traits, header=[len(before)])
    plain("40 徐汇店6月.csv", m.rows("徐汇店", 44, (6,), "XH"), [CN[k] for k in full], lambda r: line(r, *full), ["csv"])
    plain("41 虹口店5月.csv", m.rows("虹口店", 41, (5,), "HK"), ["凭证号", "业务日期", "部门", "货物名称", "数量", "单价", "含税金额"], lambda r: line(r, *full), ["csv，GBK 编码", "列名不同"], encoding="gbk")
    rows = m.rows("杨浦店", 37, (5,), "YP")
    plain("42 杨浦店5月导出.csv", rows, [CN[k] for k in full], lambda r: line(r, *full), ["csv，GBK 编码", "前面有说明行", "合计"], before=[["报表名称：销售明细"], ["导出时间：2026-06-01 09:12:33"], []], after=[["合计", "", "", "", sum(r["qty"] for r in rows), "", money(rows)]], encoding="gbk")
    plain("43 虹口店6月.csv", m.rows("虹口店", 30, (6,), "HK"), [CN[k] for k in full], lambda r: line(r, *full), ["csv，UTF-16，制表符分隔"], encoding="utf-16", sep="\t")
    plain("44 杨浦店6月.csv", m.rows("杨浦店", 33, (6,), "YP"), [CN[k] for k in (*full, "note")], lambda r: [*line(r, *full[:5]), format(r["price"], ",.2f"), format(r["amount"], ",.2f"), "客户说：\n下午再送" if r["qty"] > 30 else r["note"]], ["csv，分号分隔", "格子里有换行"], sep=";")
    plain("45 LA store April.csv", m.rows("洛杉矶店", 28, (4,), "LA", "USD"), ["Order No.", "Date (MM/DD/YYYY)", "Store", "Item", "Qty", "Unit Price (USD)", "Amount (USD)"], lambda r: [r["doc"], r["date"].strftime("%m/%d/%Y"), "洛杉矶店", *line(r, "item", "qty", "price"), "$" + format(r["amount"], ",.2f") if r["amount"] >= 0 else "-$" + format(-r["amount"], ",.2f")], ["csv，英文表头", "月/日/年", "美元"])
    serial = lambda d: (d - dt.date(1899, 12, 30)).days  # noqa: E731
    plain("46 长宁店2月.csv", m.rows("长宁店", 26, (2,), ""), ["单据号", "日期", "商品", "数量", "单价", "金额"], lambda r: ['="%s"' % r["doc"], serial(r["date"]), *line(r, "item", "qty", "price", "amount")], ["csv", "日期是 Excel 序列号", '单据号写成 ="000028"', "门店只在文件名里"])
    wide = str.maketrans("0123456789.-", "０１２３４５６７８９．－")
    plain("47 奉贤店4月.csv", m.rows("奉贤店", 24, (4,), "FX"), [" 单据号", "日期 ", "门店", "商品", "数量", "单价", " 金额 "], lambda r: [r["doc"] + " ", r["date"].strftime("%Y-%m-%d"), " 奉贤店", r["item"], str(r["qty"]).translate(wide), r["price"], str(r["amount"]).translate(wide)], ["csv，没有 BOM", "多余的空格", "全角数字"], encoding="utf-8")
    again = keep["xh"][5:13] + m.rows("徐汇店", 9, (1,), "XH")
    plain("48 徐汇店1月补交.csv", again, [CN[k] for k in full], lambda r: line(r, *full), ["csv", "八行在 01 里已经有了"], count=False)
    m.count(again[8:], "48 徐汇店1月补交.csv")
    rows, m.truth = m.truth, []
    m.count(m.damaged, "35 金山店6月.xlsx", "Sheet1")
    return {"seed": SEED, "fields": FIELDS, "files": sorted(m.files, key=lambda f: f["file"]), "rows": rows, "damagedRows": m.truth}


def totals(rows) -> dict:
    out = {}
    for r in rows:
        out[r["currency"]] = round(out.get(r["currency"], 0) + r["amount"], 2)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    place = Path(sys.argv[1])
    if place.exists() and any(place.iterdir()):
        raise SystemExit("要一个空文件夹：%s" % place)
    truth = make(place)
    truth["totals"] = totals(truth["rows"])
    (place / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=0), encoding="utf-8")
    (place / "task.txt").write_text(TASK, encoding="utf-8")
    print(len(truth["files"]), "个文件，应有", len(truth["rows"]), "行，合计", truth["totals"])
