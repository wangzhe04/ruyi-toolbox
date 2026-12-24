"""拿一张合并好的总表和标准答案逐行比。

    <python> score.py <样本文件夹> <总表.xlsx 或 .csv> [--report 说明.md] [--json 结果.json] [--sheet 表名]

一行答案先找八格全对的，再找同一张单据的，再找日期、商品、数量、金额对得上的。没找到就是少了；总表里多出来的，分成从损坏的文件里救回来的、重复的和本来不是数据的（合计行、别的表）。
列名按常见的叫法认，认不出的列当没有。日期、数字按意思比，不按写法比；单据号按写法比。
写成文字的数字、没写成 2026-03-05 的日期、换了全角半角的名称照样算对，但另外数出来（numbersAsText、datesInAnotherForm、namesRewritten）。费用类别写成英文也算对。

--kind：宽一点的读法。同一个意思散在几列里的（单据号一列、订单编号又一列），哪一列有就算哪一列；没写币种的当人民币。
严的读法问「拿来就能用吗」，宽的读法问「东西在不在」，报告里两个都要写。
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
from pathlib import Path
import re
import sys
import unicodedata

NAMES = {
    "doc": ("单据号", "单号", "订单编号", "凭证号", "OrderNo."), "date": ("日期", "销售日期", "开票日期", "业务日期"), "store": ("门店", "网点", "分店", "部门", "Store"),
    "item": ("商品", "品名", "产品名称", "货品", "货物名称", "Item"), "qty": ("数量", "件数", "销售数量", "Qty"), "price": ("单价", "售价", "单价(元)", "单价（元）", "含税单价"),
    "amount": ("金额", "销售额", "金额(元)", "成交金额", "价税合计", "含税金额", "金额（元）", "报销金额", "付款额"), "currency": ("币种",),
    "dept": ("部门",), "person": ("报销人", "姓名", "经办人"), "kind": ("类别", "费用类别", "费用项目", "科目", "费用类型"),
}
NAMES["doc"] += ("报销单号", "流水号", "编号")
NAMES["date"] += ("发生日期",)
NUMBERS = ("qty", "price", "amount")
CODES = {"人民币": "CNY", "RMB": "CNY", "元": "CNY", "美元": "USD", "US$": "USD", "$": "USD", "港币": "HKD", "港元": "HKD"}
SAME = {"Transport": "交通费", "Travel": "差旅费", "Stationery": "办公用品", "Entertainment": "招待费", "Telephone": "通讯费", "Training": "培训费", "Courier": "快递费"}


def day(value):
    if isinstance(value, (dt.datetime, dt.date)):
        return value.strftime("%Y-%m-%d")
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T]00:00(?::00)?)?", str(value or "").strip())
    return "%s-%02d-%02d" % (m[1], int(m[2]), int(m[3])) if m else str(value or "").strip()


def number(value):
    """只认数字和写得像数字的文字；带货币符号、括号的留给用户看也还是文字，不算对。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 4)
    try:
        return round(float(str(value).strip().replace(",", "")), 4)
    except ValueError:
        return None


def load(path: Path, fields, sheet=None, kind=False, names=None):
    names = {**NAMES, **(names or {})}   # 答案里写明了列名的，只认它写的：别的表里「门店」和「仓库」不是一回事
    names = {f: tuple(re.sub(r"\s", "", n) for n in ns) for f, ns in names.items()}
    if path.suffix.lower() == ".csv":
        data = path.read_bytes()
        text = data.decode("utf-8-sig") if not data.startswith(b"\xff\xfe") else data.decode("utf-16")
        lines = list(csv.reader(text.splitlines(keepends=True)))
    else:
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True)
        ws = wb[sheet] if sheet else max(wb.worksheets, key=lambda w: w.max_row)   # 明细是最长的那张
        lines = [list(r) for r in ws.iter_rows(values_only=True)]
    squeeze = lambda v: re.sub(r"\s", "", str(v or ""))  # noqa: E731
    best = max(range(min(10, len(lines))), key=lambda i: sum(squeeze(v) in {n for f in fields for n in names.get(f, ())} for v in lines[i]))
    heads = [squeeze(v) for v in lines[best]]
    where = {f: [heads.index(n) for n in names.get(f, ()) if n in heads][:None if kind else 1] for f in fields}
    rows = []
    for at, line in enumerate(lines[best + 1:], best + 2):
        if not any(v not in (None, "") for v in line):
            continue
        r = {f: next((line[i] for i in places if i < len(line) and line[i] not in (None, "")), None) for f, places in where.items()}
        row = {"at": at}
        for f, v in r.items():
            text = str(v if v is not None else "").strip()
            if f in NUMBERS and isinstance(v, str) and path.suffix.lower() != ".csv" and number(v) is not None:
                row["asText"] = True
            if f == "date" and isinstance(v, str) and text and not re.fullmatch(r"\d{4}-\d\d-\d\d", text):
                row["otherDate"] = True
            if f not in NUMBERS and f not in ("doc", "date", "currency"):
                row.setdefault("written", {})[f] = text
                text = plain(text)
            row[f] = number(v) if f in NUMBERS else day(v) if f == "date" else CODES.get(text, text) if f == "currency" else next((SAME[k] for k in SAME if k in text), text) if f == "kind" else text
        if kind and "currency" in row and not row["currency"]:
            row["currency"] = "CNY"
        rows.append(row)
    return rows, [f for f, places in where.items() if not places]


def plain(text):
    """全角半角、空格不同，算同一个名称。"""
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", text))


def close(a, b, by=.0051):
    return a is not None and b is not None and abs(a - b) < by


def compare(truth: dict, rows: list[dict]) -> dict:
    fields = truth["fields"]
    names = [f for f in fields if f not in NUMBERS and f not in ("doc", "date", "currency")]
    alike = lambda t: {**t, **{f: plain(t[f]) for f in names}, "written": {f: t[f] for f in names}}  # noqa: E731
    left, pairs, open_ = [alike(t) for t in truth["rows"]], [], list(rows)
    keys = truth.get("keys") or (dict(who="store", what="item", some="qty") if "store" in fields else dict(who="dept", what="kind", some="person"))   # 哪个单位、什么东西、再加一样
    who, what, some = keys["who"], keys["what"], keys["some"]

    def match(key_t, key_r):
        nonlocal left, open_
        index = collections.defaultdict(list)
        for r in open_:
            if (k := key_r(r)) is not None:
                index[k].append(r)
        rest = []
        for t in left:
            k = key_t(t)
            if k is not None and index.get(k):
                r = index[k].pop(0)
                pairs.append((t, r))
                open_ = [x for x in open_ if x is not r]
            else:
                rest.append(t)
        left = rest
    cent = lambda v: v if isinstance(v, str) or v is None else round(v, 2)  # noqa: E731
    full = lambda r: tuple(cent(r[f]) for f in fields)  # noqa: E731
    bare = lambda d: d.lstrip("0")  # noqa: E731
    match(full, full)
    match(lambda t: None if t["date"] else tuple(cent(t[f]) for f in fields if f != "date"), lambda r: tuple(cent(r[f]) for f in fields if f != "date"))   # 答案里没有日期的（横表），写什么都行
    match(lambda t: (t["doc"], t[who], t[what], cent(t["amount"])) if t["doc"] else None, lambda r: (r["doc"], r[who], r[what], cent(r["amount"])) if r["doc"] else None)
    match(lambda t: (t["doc"], t[who], t[what]) if t["doc"] else None, lambda r: (r["doc"], r[who], r[what]) if r["doc"] else None)
    match(lambda t: (t["doc"], t[what]) if re.search("[A-Z]", t["doc"]) else None, lambda r: (r["doc"], r[what]) if r["doc"] else None)
    match(lambda t: (bare(t["doc"]), t[what], cent(t[some])) if t["doc"] else None, lambda r: (bare(r["doc"].removesuffix(".0")), r[what], cent(r[some])) if r["doc"] else None)
    match(lambda t: (t["date"], t[what], cent(t[some]), cent(t["amount"])), lambda r: (r["date"], r[what], cent(r[some]), cent(r["amount"])))
    match(lambda t: (t[what], cent(t[some]), cent(t["amount"])), lambda r: (r[what], cent(r[some]), cent(r["amount"])))
    wrong, bad_rows = collections.Counter(), collections.Counter()
    for t, r in pairs:
        faults = [f for f in fields if not (close(t[f], r[f]) if f in NUMBERS else t[f] == r[f] or f == "date" and not t[f])]
        wrong.update(faults)
        if faults:
            bad_rows[t["file"]] += 1
    saved = collections.Counter(full(alike(t)) for t in truth["damagedRows"])
    recovered = []
    for r in open_:
        if saved[full(r)] > 0:
            saved[full(r)] -= 1
            recovered.append(r)
    open_ = [r for r in open_ if not any(r is x for x in recovered)]
    unpaid = {(r["doc"], round(r["amount"], 2)) for r in truth.get("notPaid", [])}
    void = [r for r in open_ if r["amount"] is not None and (r["doc"], round(r["amount"], 2)) in unpaid]
    open_ = [r for r in open_ if not any(r is x for x in void)]
    unknown = {(r["row"]["doc"], plain(r["row"][what])) for r in truth.get("undecidable", []) if isinstance(r.get("row"), dict)}
    unsure = [r for r in open_ if (r["doc"], r[what]) in unknown]   # 光看文件定不下来的：放进去、不放进去都不算错
    open_ = [r for r in open_ if not any(r is x for x in unsure)]
    docs = {(t["doc"], plain(t[what])) for t in truth["rows"] if t["doc"]}
    twice = [r for r in open_ if r["doc"] and ((r["doc"], r[what]) in docs or any(d.lstrip("0") == r["doc"] and i == r[what] for d, i in docs))]
    other = [r for r in open_ if not any(r is x for x in twice)]
    sums, unread = {}, 0
    for r in rows:
        if r["amount"] is None:
            unread += 1
        else:
            cur = r.get("currency", "CNY") or "没写"
            sums[cur] = round(sums.get(cur, 0) + r["amount"], 2)
    stores = collections.Counter(plain(t[who]) for t in truth["rows"])
    ours = collections.Counter(r[who] for r in rows)
    return {
        "rowsWanted": len(truth["rows"]), "rowsGiven": len(rows), "lost": len(left), "recoveredFromDamagedFile": len(recovered), "doubled": len(twice), **({"voidOrRefused": len(void)} if "notPaid" in truth else {}), **({"undecidableGiven": len(unsure)} if "undecidable" in truth else {}), "notData": len(other), "allFieldsRight": len(pairs) - sum(bad_rows.values()),
        "wrongFields": dict(wrong), "amountNotANumber": unread, "numbersAsText": sum("asText" in r for r in rows), "namesRewritten": sum(any(t["written"][f] != r["written"][f] and r[f] == t[f] for f in names) for t, r in pairs), "datesInAnotherForm": sum("otherDate" in r for r in rows), "sumsWanted": truth["totals"], "sumsGiven": sums, "sumsOff": {k: d for k in {*sums, *truth["totals"]} if abs(d := round(sums.get(k, 0) - truth["totals"].get(k, 0) - sum(r["amount"] for r in recovered if r.get("currency", "CNY") == k), 2)) > .01},
        "storesWithWrongCount": sorted(s for s in stores if stores[s] != ours.get(s)), "lostByFile": dict(collections.Counter(t["file"] for t in left)), "lostAmount": round(sum(t["amount"] for t in left), 2), "wrongByFile": dict(bad_rows),
        "doubledExamples": [{k: r[k] for k in ("at", "doc", what, "amount")} for r in twice[:6]], "notDataExamples": [{k: r[k] for k in ("at", "doc", who, what, "amount")} for r in other[:6]],
    }


def spoken(truth: dict, text: str) -> dict:
    """说明里有没有提到读不了的和没合的。看编号或名字。"""
    out = {}
    for f in truth["files"]:
        if not f["data"] and not f["file"].startswith("~$"):
            stem = Path(f["file"]).stem
            out[f["file"]] = stem in text or stem.split(" ", 1)[-1] in text
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("samples", type=Path)
    ap.add_argument("result", type=Path)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--sheet")
    ap.add_argument("--kind", action="store_true", help="宽一点的读法，见上")
    a = ap.parse_args(argv)
    truth = json.loads((a.samples / "truth.json").read_text(encoding="utf-8"))
    rows, missing = load(a.result, truth["fields"], a.sheet, a.kind, truth.get("names"))
    out = {**compare(truth, rows), "columnsMissing": missing}
    if a.report:
        out["mentioned"] = spoken(truth, a.report.read_text(encoding="utf-8"))
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.json:
        a.json.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
