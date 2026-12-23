"""What the gate metrics do not show about tables: merged cells, and numbers that are wrong without a warning.

    python table_detail.py <manifest.json> <aligned.json> <run folder>

Works on the same machine-proposed alignment as benchmark.py --provisional. A number counts as
"wrong" when the engine puts another number where the gold number belongs, by position in the table
or by the span the aligner found; "missing" when there is nothing. MinerU, Docling and Paddle report no
confidence per cell in these outputs, so every wrong number is a silent one.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from align_candidate import docling_blocks, mineru_blocks, paddle_blocks
from benchmark import local_file, normalize, read_json, validate, write_json

NUMBER = re.compile(r"[-+(]?[¥￥$]?\d[\d,]*(?:\.\d+)?%?\)?")


def page_detail(truth, aligned, cells):
    """cells: {(row, col): text} of the engine's own table grid."""
    out, faults = Counter(), []
    found = {b["goldId"]: b for b in aligned}
    for gold in truth["blocks"]:
        cell = gold.get("cell")
        if not cell:
            continue
        want, hit = normalize(gold["text"]), found.get(gold["id"])
        text = normalize(hit["text"]) if hit else None
        if cell["rowSpan"] * cell["colSpan"] > 1:
            out["merged"] += 1
            out["mergedRight"] += bool(hit and text == want and hit["cell"] == cell)
            out["mergedTextRight"] += bool(hit and text == want)
        if gold.get("keyNumber"):
            out["numbers"] += 1
            there = normalize(cells.get((cell["row"], cell["col"]), ""))
            if text == want:
                out["numberRight"] += 1
                if hit["cell"] != cell:   # read correctly, but a program that takes cell (row, col) gets something else
                    out["numberRightWrongPlace"] += 1
                    if there != want and NUMBER.fullmatch(there or " "):
                        out["otherNumberAtItsPlace"] += 1
            else:
                kind = "numberMissing" if not text else "numberWrong"
                out[kind] += 1
                faults.append({"want": gold["text"], "got": hit["text"] if hit else None, "atItsPlace": there or None})
    return out, faults


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", type=Path)
    ap.add_argument("aligned", type=Path)
    ap.add_argument("run", type=Path)
    ap.add_argument("--output", type=Path)
    a = ap.parse_args()
    manifest, aligned, run = validate(a.manifest), read_json(a.aligned), read_json(a.run / "run.json")
    blocks_of = {"docling": docling_blocks, "paddle": paddle_blocks, "mineru": mineru_blocks}[run["engine"]]
    pages, raws = {p["id"]: p for p in manifest["pages"]}, {p["id"]: p for p in run["pages"]}
    totals, faults, whole = defaultdict(Counter), [], defaultdict(lambda: [0, 0])
    for row in aligned["pages"]:
        page = pages[row["id"]]
        truth = read_json(local_file(a.manifest.parent, page["annotation"]))
        cells = {}
        if row["status"] == "succeeded":
            for b in blocks_of(read_json(a.run / raws[row["id"]]["rawFile"])):
                if b["cell"]:
                    cells.setdefault((b["cell"]["row"], b["cell"]["col"]), b["text"])
        got, bad = page_detail(truth, row.get("blocks", []), cells)
        totals[page["category"]].update(got)
        faults += [{"page": row["id"], **f} for f in bad]
        golds = [g for g in truth["blocks"] if g.get("cell")]
        if golds:   # a table that needs no correction at all
            hits = {b["goldId"]: b for b in row.get("blocks", [])}
            fine = all(g["id"] in hits and normalize(hits[g["id"]]["text"]) == normalize(g["text"]) and hits[g["id"]]["cell"] == g["cell"] for g in golds)
            whole[page["category"]][0] += fine
            whole[page["category"]][1] += 1
    report = {"engine": run["engine"], "profile": run["profile"], "categories": {k: dict(v) for k, v in sorted(totals.items()) if v},
              "tablesWithoutAnyFault": {k: "%d of %d" % tuple(v) for k, v in sorted(whole.items())}, "wrongOrMissingNumbers": faults}
    if a.output:
        write_json(a.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
