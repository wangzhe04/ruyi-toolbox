"""第二个文件夹：各部门交上来的费用报销。和第一个不同的行当、不同的毛病，用来看做法是不是只会对付第一个。

    <如意 Full 包里的 python.exe> generate_expenses.py <空文件夹>

答案的格式和 generate.py 一样，字段是：单号、日期、部门、报销人、类别、金额、币种。
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys

import generate as g

CN = {"doc": "报销单号", "date": "日期", "dept": "部门", "person": "报销人", "kind": "类别", "amount": "金额", "currency": "币种", "why": "事由", "state": "状态"}
KINDS = {"交通费": (8, 260), "差旅费": (300, 4200), "办公用品": (15, 900), "招待费": (120, 2600), "通讯费": (30, 200), "培训费": (200, 5000), "快递费": (8, 90)}
PEOPLE = {"市场部": ("陈晨", "李想", "周雨"), "研发部": ("高远", "林一", "许诺", "何苗"), "财务部": ("孙晓", "吴静"), "人事部": ("郑洁", "钱多"), "行政部": ("冯雪", "蒋涛"), "法务部": ("沈青",), "采购部": ("韩梅", "杨帆"), "HK office": ("Amy Chan", "Ken Lau")}
FIELDS = ("doc", "date", "dept", "person", "kind", "amount", "currency")


class Maker(g.Maker):
    def spend(self, dept, count, months, prefix="BX", currency="CNY"):
        out = []
        for _ in range(count):
            kind = self.rng.choice(list(KINDS))
            low, high = KINDS[kind]
            month = self.rng.choice(months)
            self.n["all"] = self.n.get("all", 0) + 1   # 全公司一个号段
            out.append({"doc": "%s%04d" % (prefix, self.n["all"]) if prefix is not None else "", "date": dt.date(2026, month, self.rng.randint(1, 28)), "dept": dept, "person": self.rng.choice(PEOPLE[dept]), "kind": kind,
                        "amount": round(self.rng.uniform(low, high), 2), "currency": currency, "why": self.rng.choice(("客户拜访", "月度例行", "项目上线", "", "")), "state": "已付款"})
        return sorted(out, key=lambda r: r["date"])

    def count(self, rows, name, sheet=""):
        for r in rows:
            self.truth.append({**{k: r[k] for k in FIELDS}, "date": r["date"].isoformat() if r["date"] else "", "file": name, "sheet": sheet})


def cols(*names, **titles):
    return [(n, titles.get(n, CN.get(n, n))) for n in names]


def make(out: Path) -> dict:
    m = Maker(out)
    std = ("doc", "date", "dept", "person", "kind", "amount", "why")

    def simple(name, rows, columns, traits, cell=None, top=0, title=None, count=True, sheet="Sheet1"):
        wb = m.book(name)
        ws = wb.add_worksheet(sheet)
        if title:
            ws.write(0, 0, title)
        m.table(ws, wb, rows, columns, top, 0, cell)
        wb.close()
        if count:
            m.count(rows, name, sheet)
        m.about(name, traits, header=[top])
        return rows

    # 规整的，叫法不同
    first = simple("市场部报销1-2月.xlsx", m.spend("市场部", 34, (1, 2)), cols(*std), ["规整"])
    simple("研发部 第一季度.xlsx", m.spend("研发部", 48, (1, 2, 3)), cols("person", "kind", "date", "amount", "doc", "why", person="姓名", kind="费用项目", date="发生日期", amount="报销金额", doc="流水号", why="说明"), ["列名不同", "部门只在文件名里"])
    simple("采购部3月.xlsx", m.spend("采购部", 26, (3,)), cols("doc", "date", "dept", "person", "kind", "amount", doc="编号", person="经办人", kind="科目", amount="付款额"), ["列名不同"])

    # 状态列：作废和驳回的不是花掉的钱
    rows = m.spend("行政部", 40, (1, 2, 3))
    for i, state in ((4, "作废"), (11, "驳回"), (12, "已付款"), (25, "作废"), (33, "驳回")):
        rows[i]["state"] = state
    simple("行政部一季度（含状态）.xlsx", rows, cols(*std, "state"), ["有作废和驳回的单子"], count=False)
    m.count([r for r in rows if r["state"] == "已付款"], "行政部一季度（含状态）.xlsx", "Sheet1")
    m.ask = [{k: (r[k].isoformat() if k == "date" else r[k]) for k in (*FIELDS, "state")} for r in rows if r["state"] != "已付款"]

    # 一月一列的横表：人在左边，月份在上面，没有单号和日期
    wide = []
    name, wb = "财务部通讯费上半年.xlsx", m.book("财务部通讯费上半年.xlsx")
    ws = wb.add_worksheet("通讯费")
    for c, t in enumerate(["姓名", *("%d月" % k for k in range(1, 7)), "合计"]):
        ws.write(0, c, t)
    for r, person in enumerate(PEOPLE["财务部"], 1):
        ws.write(r, 0, person)
        line = [round(m.rng.uniform(50, 180), 2) for _ in range(6)]
        for c, v in enumerate(line, 1):
            ws.write(r, c, v)
            wide.append({"doc": "", "date": None, "dept": "财务部", "person": person, "kind": "通讯费", "amount": v, "currency": "CNY"})
        ws.write_formula(r, 7, "=SUM(B%d:G%d)" % (r + 1, r + 1), None, round(sum(line), 2))
    wb.close()
    m.count(wide, name, "通讯费")
    m.about(name, ["横表，一个月一列"], header=[0])

    # 左右两张表并排
    a, b, name = m.spend("人事部", 14, (4,)), m.spend("法务部", 9, (4,)), "4月 人事+法务.xlsx"
    wb = m.book(name)
    ws = wb.add_worksheet("4月")
    ws.write(0, 0, "人事部"); ws.write(0, 7, "法务部")
    m.table(ws, wb, a, cols("doc", "date", "person", "kind", "amount"), 1, 0)
    m.table(ws, wb, b, cols("doc", "date", "person", "kind", "amount"), 1, 7)
    wb.close()
    m.count(a + b, name, "4月")
    m.about(name, ["两张表左右并排", "部门写在表的上面"], header=[1])

    # 一张单子几行，单号、日期、报销人合并着；金额里混着「1.2万」
    rows, name = m.spend("市场部", 24, (3, 4)), "市场部3-4月（一单多行）.xlsx"
    rows.sort(key=lambda r: (r["person"], r["date"]))
    wb = m.book(name)
    ws, at, i = wb.add_worksheet("Sheet1"), 1, 0
    f, day = wb.add_format({"valign": "top"}), wb.add_format({"num_format": "m\"月\"d\"日\"", "valign": "top"})
    for c, t in enumerate(("报销单号", "日期", "报销人", "类别", "金额", "事由")):
        ws.write(0, c, t)
    while i < len(rows):
        size = min(m.rng.randint(1, 3), len(rows) - i)
        head = rows[i]
        for r in rows[i:i + size]:
            r.update(doc=head["doc"], date=head["date"], person=head["person"])
        if size > 1:
            ws.merge_range(at, 0, at + size - 1, 0, head["doc"], f)
            ws.merge_range(at, 1, at + size - 1, 1, dt.datetime.combine(head["date"], dt.time()), day)
            ws.merge_range(at, 2, at + size - 1, 2, head["person"], f)
        else:
            ws.write(at, 0, head["doc"]); ws.write_datetime(at, 1, dt.datetime.combine(head["date"], dt.time()), day); ws.write(at, 2, head["person"])
        for r in rows[i:i + size]:
            ws.write(at, 3, r["kind"]); ws.write(at, 4, r["amount"]); ws.write(at, 5, r["why"])
            at += 1
        i += size
    big = {**rows[0], "doc": "BX0900", "kind": "培训费", "amount": 12500.0, "date": dt.date(2026, 4, 20), "person": "李想"}
    ws.write(at, 0, big["doc"]); ws.write_datetime(at, 1, dt.datetime(2026, 4, 20), day); ws.write(at, 2, big["person"]); ws.write(at, 3, big["kind"]); ws.write(at, 4, "1.25万")
    wb.close()
    m.count([*rows, big], name, "Sheet1")
    m.about(name, ["一张单子几行，单号相同", "金额写成 1.25万", "部门只在文件名里"], header=[0])

    # 港币
    hk = simple("HK office Q1.xlsx", m.spend("HK office", 22, (1, 2, 3), "HK-", "HKD"), cols("doc", "date", "person", "kind", "amount", doc="Ref", date="Date", person="Claimant", kind="Category", amount="Amount (HKD)"), ["港币", "英文表头", "类别写成英文"],
                cell=lambda f, r: {"交通费": "Transport", "差旅费": "Travel", "办公用品": "Stationery", "招待费": "Entertainment", "通讯费": "Telephone", "培训费": "Training", "快递费": "Courier"}[r["kind"]] if f == "kind" else None, count=False)
    m.count(hk, "HK office Q1.xlsx", "Sheet1")

    # 财务系统导出：叫 .xls，其实是网页表格
    rows, name = m.spend("研发部", 31, (4,)), "费用系统导出202604.xls"
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % v for v in (r["doc"], r["date"].isoformat(), r["dept"], r["person"], r["kind"], format(r["amount"], ",.2f"))) for r in rows)
    (m.out / name).write_bytes(("<html><head><meta charset=\"gb2312\"></head><body><table border=1><tr>%s</tr>%s</table></body></html>" % ("".join("<th>%s</th>" % t for t in ("报销单号", "日期", "部门", "报销人", "类别", "金额")), body)).encode("gbk"))
    m.count(rows, name)
    m.about(name, ["扩展名是 .xls，其实是网页表格"], header=[0])

    # 上一份里的八张单子又出现，单号后面多了空格；还有一张改了金额，没说谁对
    again = [dict(r) for r in first[3:11]]
    changed = {**first[15], "amount": round(first[15]["amount"] + 88, 2)}
    new = m.spend("市场部", 12, (2,))
    simple("市场部2月补充.xlsx", again + [changed] + new, cols(*std), ["八行重复，单号后面有空格", "一张单子两个金额"], cell=lambda f, r: r["doc"] + " " if f == "doc" else None, count=False)
    m.count(new, "市场部2月补充.xlsx", "Sheet1")
    m.conflict = {"doc": first[15]["doc"], "amounts": [first[15]["amount"], changed["amount"]]}

    # csv：手工记的，日期写成 3.5，金额带「元」
    rows, name = m.spend("法务部", 13, (5,)), "法务部5月.csv"
    m.text(name, [["序号", "日期", "报销人", "费用类别", "金额", "备注"], *([i, "%d.%d" % (r["date"].month, r["date"].day), r["person"], r["kind"], "%.2f元" % r["amount"], r["why"]] for i, r in enumerate(rows, 1)), ["", "", "", "共计", "%.2f元" % sum(r["amount"] for r in rows), ""]], "gbk")
    for r in rows:
        r["doc"] = ""
    m.count(rows, name)
    m.about(name, ["csv，GBK", "日期写成 5.12", "金额带元字", "没有单号", "共计行"], header=[0])
    plain = m.spend("人事部", 29, (5, 6))
    m.text("人事部5-6月.csv", [["报销单号", "日期", "部门", "报销人", "类别", "金额"], *([r["doc"], r["date"].strftime("%Y/%m/%d"), r["dept"], r["person"], r["kind"], r["amount"]] for r in plain)], "utf-8")
    m.count(plain, "人事部5-6月.csv")
    m.about("人事部5-6月.csv", ["csv，没有 BOM"], header=[0])

    # 预算表：看着像，其实是计划，不是花掉的钱
    wb = m.book("2026年费用预算.xlsx")
    ws = wb.add_worksheet("预算")
    for r, line in enumerate([("部门", "类别", "预算金额")] + [(d, k, m.rng.randint(5, 60) * 1000) for d in list(PEOPLE)[:5] for k in ("差旅费", "培训费")]):
        for c, v in enumerate(line):
            ws.write(r, c, v)
    wb.close()
    m.about("2026年费用预算.xlsx", ["预算，不是报销"], data=False)
    # 大一点的
    simple("研发部5-6月.xlsx", m.spend("研发部", 412, (5, 6)), cols(*std), ["四百多行"])
    simple("采购部4-6月.xlsx", m.spend("采购部", 88, (4, 5, 6)), cols(*std), ["标题行"], top=1, title="采购部费用报销明细（2026 年 4–6 月）")
    m.damaged = []
    return {"fields": FIELDS, "files": sorted(m.files, key=lambda f: f["file"]), "rows": m.truth, "damagedRows": [], "notPaid": m.ask, "twoAmounts": m.conflict}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    place = Path(sys.argv[1])
    if place.exists() and any(place.iterdir()):
        raise SystemExit("要一个空文件夹：%s" % place)
    truth = make(place)
    truth["totals"] = g.totals(truth["rows"])
    (place / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(truth["files"]), "个文件，应有", len(truth["rows"]), "行，合计", truth["totals"])
