"""工作台的读写工具，按原样调用它自己的代码。结果是一行 JSON。

    python tools.py file_read <路径> [offset]          全部工作表依次给出，单元格写成「B2: 值」；truncated 时用 nextOffset 接着读
    python tools.py excel_read <参数.json>              参数：path, sheet, range, include_formulas, max_rows
    python tools.py write_excel <参数.json>             参数：path, data, headers, sheet_name
"""
import json, os, subprocess, sys, logging
logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
def file_read(path, offset=0):
    if path.lower().endswith((".csv", ".txt", ".tsv", ".json", ".md")):   # 工作台把它们当文字读
        data = open(path, "rb").read()
        for enc in ("utf-8-sig", "gb18030"):
            try:
                text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else enc); break
            except UnicodeDecodeError:
                continue
        piece = text[offset:offset + 40000]
        return {"ok": True, "content": piece, "totalChars": len(text), "truncated": offset + len(piece) < len(text), **({"nextOffset": offset + len(piece)} if offset + len(piece) < len(text) else {})}
    opts = {"offset": offset, "limit": 40000, "includeImages": False, "imageOffset": 0, "imageLimit": 1, "pageOffset": 1, "pageLimit": 2}
    r = subprocess.run([sys.executable, os.path.join(HERE, "native-file-read.py"), path, json.dumps(opts)], capture_output=True, text=True, encoding="utf-8")
    return json.loads(r.stdout)
name, arg = sys.argv[1:3]
if name == "file_read":
    out = file_read(arg, int(sys.argv[3]) if len(sys.argv) > 3 else 0)
else:
    args = json.load(open(arg, encoding="utf-8-sig"))
    if name == "excel_read":
        from ai_computer_control.tools.office_read import excel_read as run
    else:
        from ai_computer_control.tools.document import write_excel as run
    out = run(**args)
print(json.dumps(out, ensure_ascii=False, default=str))
