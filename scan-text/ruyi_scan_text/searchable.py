"""可搜索的 PDF：看上去和原来一样，认出来的字看不见地压在页面上，看 PDF 的程序就能查找和复制。

原件是 PDF：每一页原样留着，只在上面加一层字；本来就有文字的页不动。原件是图片：图片原样放进新的 PDF。
做完以后逐页核对：样子和原来一不一样，字在不在该在的地方。有一条不对就不交出去。"""
from __future__ import annotations

import io
import math
import os
from pathlib import Path
import struct
import unicodedata
import zlib

from .pages import MAX_PAGES, Images, Pdf, Photo, open_pages

LOOK = 700   # 核对样子时，长边画成这么多像素
HAS_WORDS = 50   # 一页本来就有这么多字，就算搜得到了


class CopyProblem(Exception):
    """这份副本做不了，或者做出来不对。文字结果不受影响。"""


def blank_font() -> bytes:
    """一个没有笔画的字体（TrueType）：0 号空着，1 号占一整个字宽，2 号占半个。

    字反正不显示，但看 PDF 的程序要靠字的大小来选中、查找，有的还不认没有带字体的 PDF。
    每个字只有一条来回重合的斜线：有大小，没有面积，就算有程序把它画出来也看不见。"""
    def shape(wide):
        points = struct.pack(">3B", 1, 1, 1) + struct.pack(">3h", 0, wide, -wide) + struct.pack(">3h", -200, 1000, -1000)
        data = struct.pack(">5hHH", 1, 0, -200, wide, 800, 2, 0) + points
        return data + b"\0" * (-len(data) % 4)
    whole, half = shape(1000), shape(500)
    tables = {
        b"glyf": whole + half,
        b"head": struct.pack(">IIIIHHqqhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 0, 1000, 0, 0, 0, -200, 1000, 800, 0, 8, 2, 0, 0),
        b"hhea": struct.pack(">IhhhHhhhhhh4hhH", 0x10000, 800, -200, 0, 1000, 0, 0, 1000, 1, 0, 0, 0, 0, 0, 0, 0, 3),
        b"hmtx": struct.pack(">HhHhHh", 1000, 0, 1000, 0, 500, 0),
        b"loca": struct.pack(">4H", 0, 0, len(whole) // 2, len(whole + half) // 2),
        b"maxp": struct.pack(">IH13H", 0x10000, 3, 3, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0),
    }
    def add_up(data):
        data += b"\0" * (-len(data) % 4)
        return sum(struct.unpack(">%dI" % (len(data) // 4), data)) & 0xFFFFFFFF
    out, body, at = struct.pack(">IHHHH", 0x10000, len(tables), 64, 2, len(tables) * 16 - 64), b"", 12 + 16 * len(tables)
    for name, data in sorted(tables.items()):
        out += name + struct.pack(">III", add_up(data), at + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    data = out + body
    where = struct.unpack(">I", data[data.index(b"head") + 8:][:4])[0] + 8   # 整个文件的校验数写在这里
    return data[:where] + struct.pack(">I", (0xB1B0AFBA - add_up(data)) & 0xFFFFFFFF) + data[where + 4:]


class Writer:
    """一边做一边写到磁盘的 PDF，几百页也不占内存。"""

    def __init__(self, out):
        self.out, self.at, self.length, self.pages, self.letters = out, [], 0, [], {}
        self._write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        self.catalog, self.tree, self.font = self.reserve(), self.reserve(), self.reserve()

    def _write(self, data: bytes) -> None:
        self.out.write(data)
        self.length += len(data)

    def reserve(self) -> int:
        self.at.append(0)
        return len(self.at)

    def put(self, body: bytes, number: int = 0) -> int:
        number = number or self.reserve()
        self.at[number - 1] = self.length
        self._write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
        return number

    def stream(self, head: str, data: bytes) -> int:
        return self.put(b"<<%s/Length %d>>stream\n" % (head.encode(), len(data)) + data + b"\nendstream")

    def words(self, lines) -> bytes:
        """看不见的几行字。lines：[(文字, 起点, 终点, 往上一个字高的地方)]，都是页面自己的坐标。"""
        out = []
        for text, start, end, up in lines:
            codes = [self.letters.setdefault(ch, len(self.letters) + 1) for ch in text]
            wide = sum(width(ch) for ch in text) / 1000
            a, b = ((end[i] - start[i]) / wide for i in (0, 1))
            c, d = (up[i] - start[i] for i in (0, 1))
            out.append("%.5f %.5f %.5f %.5f %.3f %.3f Tm<%s>Tj" % (a, b, c, d, *start, "".join("%04X" % n for n in codes)))
        return ("q BT 3 Tr/F 1 Tf\n%s\nET Q" % "\n".join(out)).encode()

    def page(self, box, lines, picture: int = 0, turn: int = 0) -> None:
        """box 是 (左, 下, 右, 上)。picture 是整页的图片，turn 是看的时候要顺时针转多少度。"""
        w, h = box[2:]
        put = {0: (w, 0, 0, h, 0, 0), 90: (0, -h, w, 0, 0, h), 180: (-w, 0, 0, -h, w, h), 270: (0, h, -w, 0, w, 0)}[turn]
        draw = b"q %.3f %.3f %.3f %.3f %.3f %.3f cm/P Do Q\n" % put if picture else b""
        content = self.stream("/Filter/FlateDecode", zlib.compress(draw + self.words(lines)))
        self.pages.append(self.put(b"<</Type/Page/Parent %d 0 R/MediaBox[%.3f %.3f %.3f %.3f]/Resources<</Font<</F %d 0 R>>%s>>/Contents %d 0 R>>" % (
            self.tree, *box, self.font, b"/XObject<</P %d 0 R>>" % picture if picture else b"", content)))

    def close(self) -> None:
        letters = list(self.letters)
        rows = ["<%04X><%s>" % (n, ch.encode("utf-16-be").hex()) for n, ch in enumerate(letters, 1)]
        known = "".join("%d beginbfchar\n%s\nendbfchar\n" % (len(part), "\n".join(part)) for part in (rows[i:i + 100] for i in range(0, len(rows), 100)))
        meaning = self.stream("/Filter/FlateDecode", zlib.compress((
            "/CIDInit/ProcSet findresource begin 12 dict begin begincmap/CIDSystemInfo<</Registry(Adobe)/Ordering(UCS)/Supplement 0>>def/CMapName/Ruyi def/CMapType 2 def\n"
            "1 begincodespacerange\n<0000><FFFF>\nendcodespacerange\n" + known + "endcmap CMapName currentdict/CMap defineresource pop end end").encode()))
        shape = blank_font()
        shape = self.stream("/Filter/FlateDecode/Length1 %d" % len(shape), zlib.compress(shape))
        about = self.put(b"<</Type/FontDescriptor/FontName/RuyiScanText/Flags 4/FontBBox[0 -200 1000 800]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 800/StemV 80/FontFile2 %d 0 R>>" % shape)
        shapes = self.stream("/Filter/FlateDecode", zlib.compress(b"\0\0" + b"".join(b"\0\1" if width(ch) == 1000 else b"\0\2" for ch in letters)))
        child = self.put(b"<</Type/Font/Subtype/CIDFontType2/BaseFont/RuyiScanText/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor %d 0 R/CIDToGIDMap %d 0 R/DW 1000/W[1[%s]]>>" % (
            about, shapes, " ".join(str(width(ch)) for ch in letters).encode()))
        self.put(b"<</Type/Font/Subtype/Type0/BaseFont/RuyiScanText/Encoding/Identity-H/DescendantFonts[%d 0 R]/ToUnicode %d 0 R>>" % (child, meaning), self.font)
        self.put(b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(b"%d 0 R" % n for n in self.pages), len(self.pages)), self.tree)
        self.put(b"<</Type/Catalog/Pages %d 0 R>>" % self.tree, self.catalog)
        start = self.length
        self._write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(self.at) + 1) + b"".join(b"%010d 00000 n \n" % at for at in self.at)
                    + b"trailer\n<</Size %d/Root %d 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(self.at) + 1, self.catalog, start))


def width(ch: str) -> int:
    """一个字占多宽，千分之几个字高。汉字和全角标点是一整个，别的算半个。"""
    return 1000 if unicodedata.east_asian_width(ch) in "WFA" else 500


def clean(text: str) -> str:
    return "".join(ch for ch in text if ch.isprintable()).strip()


def places(page: dict) -> list[tuple]:
    """这一页每行字在图上的 (文字, 起点, 终点, 往上一个字高的地方)，像素，左上角是原点。

    page 里只有框住这一行的长方形，和整页转了多少（turned）、歪了多少（tilt）；字的方向由这两个数算出来。"""
    (w, h), a = page["size"], math.radians(page.get("tilt", 0))
    along = {0: (math.cos(a), math.sin(a)), 90: (-math.sin(a), math.cos(a)), 180: (-math.cos(a), -math.sin(a)), 270: (math.sin(a), -math.cos(a))}[page.get("turned", 0)]
    down = (-along[1], along[0])
    out = []
    for line in page["lines"]:
        text = clean(line["text"])
        left, top, right, low = (v * n for v, n in zip(line["box"], (w, h, w, h)))
        if not text or right <= left or low <= top:
            continue
        long, high = (low - top, right - left) if page.get("turned", 0) in (90, 270) else (right - left, low - top)
        c, s = math.cos(a), abs(math.sin(a))
        straight, tall = (long * c - high * s) / (c * c - s * s), (high * c - long * s) / (c * c - s * s)
        if straight > 0 and tall > .2 * high:   # 歪着的一行，框比字高；靠边被裁掉的算不出来，就照框的大小
            long, high = straight, tall
        x, y = (left + right) / 2, (top + low) / 2
        start = (x - along[0] * long / 2 + down[0] * .3 * high, y - along[1] * long / 2 + down[1] * .3 * high)
        out.append((text, start, (start[0] + along[0] * long, start[1] + along[1] * long), (start[0] - down[0] * high, start[1] - down[1] * high)))
    return out


def make(source, rows: list[dict], out: Path) -> dict:
    """source 是一直开着的原件，rows 是读好的页。写到 out，回 {pages: 一共几页, added: 加了字的页, had: 本来就有字的页, signed: 原件有没有数字签名}。"""
    book = open_pages(source)
    try:
        return _over(book, rows, out) if isinstance(book, Pdf) else _pictures(book, source, rows, out)
    except CopyProblem:
        out.unlink(missing_ok=True)
        raise
    finally:
        book.close()


# ── 原件是图片 ──────────────────────────────────────────────

TURNS = {1: 0, 3: 180, 6: 90, 8: 270}   # 手机照片的附注：看的时候要顺时针转多少。另外四种还要照镜子，没有手机这样写


def bare(data: bytes) -> bytes:
    """照片去掉附带的说明（拍摄地点、时间、手机型号、小图）：用户把副本发给别人时想不到它还在里面。画面的数据一个字节都不动。"""
    out, at = data[:2], 2
    while data[at] == 0xFF:
        kind, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if kind == 0xDA:
            return out + data[at:]
        if not (kind in range(0xE1, 0xF0) and kind not in (0xE2, 0xEE) or kind == 0xFE):   # 留下颜色的说明：E2 是色彩配置，EE 说明颜色怎么存的
            out += data[at:at + 2 + length]
        at += 2 + length
    raise ValueError("not a JPEG")


def _pictures(book: Images | Photo, source, rows, out: Path) -> dict:
    wanted = {p["page"]: p for p in rows if places(p)}
    if not wanted:
        raise CopyProblem("没有认出文字，加不了。")
    with open(out, "wb") as fh:
        pdf = Writer(fh)
        for number in range(1, book.count + 1):
            head, data, (w, h), dpi, lines, turn = _picture(book, source, number, wanted.get(number))
            scale = 72 / dpi
            to = lambda p, s=scale, tall=h: (p[0] * s, (tall - p[1]) * s)  # noqa: E731
            pdf.page((0, 0, w * scale, h * scale), [(t, to(a), to(b), to(c)) for t, a, b, c in lines], pdf.stream("/Type/XObject/Subtype/Image" + head, data), turn)
        pdf.close()
        fh.flush()
        os.fsync(fh.fileno())
    return {"pages": book.count, "added": sorted(wanted), "had": [], "signed": False}


def _picture(book: Images | Photo, source, number: int, row):
    """一张图片怎样放进 PDF：(说明, 数据, 看上去的大小, 每英寸多少像素, 这一页的字, 要转多少)。照片的画面原样放进去，别的不丢像素地存。"""
    image = book.page(number)
    if isinstance(book, Photo):   # PDF 不认 HEIC 的压缩，不丢像素地存又要大十来倍
        size, jpeg = image.size, io.BytesIO()
        image.save(jpeg, "JPEG", quality=92, subsampling=0)
        return "/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode" % size, jpeg.getvalue(), size, max(size) / 11.69, places({**row, "size": size}) if row else [], 0
    size, had = image.size, book.image.info.get("dpi") or (0, 0)
    try:
        dpi = float(had[0])
    except (TypeError, ValueError, ZeroDivisionError):
        dpi = 0
    if not 72 < dpi <= 1200:   # 没有写，或者写的是屏幕的 72：长边当作一张 A4
        dpi = max(size) / 11.69
    lines = places({**row, "size": size}) if row else []
    turn = TURNS.get(book.image.getexif().get(0x112, 1))
    if book.image.format in ("JPEG", "MPO") and book.image.mode in ("RGB", "L") and turn is not None and sorted(book.image.size) == sorted(size):
        try:
            source.seek(0)
            data = bare(source.read())
            return "/Width %d/Height %d/ColorSpace/%s/BitsPerComponent 8/Filter/DCTDecode" % (*book.image.size, "DeviceGray" if book.image.mode == "L" else "DeviceRGB"), data, size, dpi, lines, turn
        except (ValueError, IndexError, struct.error):
            pass   # 结构很特别的照片：照别的图片那样存
    if image.getbands() == ("R", "G", "B") and book.image.mode == "1":
        image = image.convert("1", dither=0) if set(c for _n, c in image.getcolors(2) or ()) <= {(0, 0, 0), (255, 255, 255)} else image.convert("L")
    elif book.image.mode == "L":
        image = image.convert("L")
    png = io.BytesIO()
    image.save(png, "PNG")
    data, at, body = png.getvalue(), 8, b""
    while at < len(data):   # PNG 里的数据原样就是 PDF 认得的压缩格式
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body += data[at + 8:at + 8 + length] if kind == b"IDAT" else b""
        at += length + 12
    colours, bits = {"1": (1, 1), "L": (1, 8), "RGB": (3, 8)}[image.mode]
    head = "/Width %d/Height %d/ColorSpace/%s/BitsPerComponent %d/Filter/FlateDecode/DecodeParms<</Predictor 15/Colors %d/BitsPerComponent %d/Columns %d>>" % (
        *size, "DeviceRGB" if colours == 3 else "DeviceGray", bits, colours, bits, size[0])
    return head, body, size, dpi, lines, 0


# ── 原件是 PDF ──────────────────────────────────────────────

FINE = 16   # 换算位置时，一个像素再分这么多份


def _over(book: Pdf, rows, out: Path) -> dict:
    import ctypes
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = book.file
    if raw.FPDF_GetSecurityHandlerRevision(doc) != -1:
        raise CopyProblem("这个 PDF 设了权限保护，不改动它。")
    layer, added, had, moved = out.with_suffix(".layer"), [], [], []

    def words(page) -> int:
        text = page.get_textpage()
        try:
            return len("".join(text.get_text_range().split()))
        finally:
            text.close()
    try:
        with open(layer, "wb") as fh:
            pdf = Writer(fh)
            for row in rows:
                if not places(row):
                    continue
                page = doc[row["page"] - 1]
                if words(page) >= HAS_WORDS:   # 本来就有字，或者扫描软件自己藏过一层：再加一层，查找时每个词都会出现两次
                    had.append(row["page"])
                    page.close()
                    continue
                w, h = (n * FINE for n in row["size"])
                x, y = ctypes.c_double(), ctypes.c_double()

                def to(point, page=page, w=w, h=h):   # 图上的位置 → 页面自己的坐标。页面自带的旋转和裁边都算在里面
                    if not raw.FPDF_DeviceToPage(page, 0, 0, w, h, 0, round(point[0] * FINE), round(point[1] * FINE), x, y):
                        raise CopyProblem("这个 PDF 的页面大小很特别，对不准位置。")
                    return x.value, y.value
                corners = [to(p) for p in ((0, 0), (w / FINE, 0), (0, h / FINE), (w / FINE, h / FINE))]
                left, low = min(p[0] for p in corners), min(p[1] for p in corners)
                here = lambda point: (to(point)[0] - left, to(point)[1] - low)  # noqa: E731 - 这一层总从 (0, 0) 开始，放上去的时候再挪
                pdf.page((0, 0, max(p[0] for p in corners) - left, max(p[1] for p in corners) - low), [(t, here(a), here(b), here(c)) for t, a, b, c in places(row)])
                added.append(row["page"])
                moved.append((left, low))
                page.close()
            pdf.close()
        if not added:
            raise CopyProblem("每一页本来就有文字，原件已经可以搜索，不用再做。" if had else "没有认出文字，加不了。")
        over = pdfium.PdfDocument(layer)
        try:
            for i, number in enumerate(added):
                page = doc[number - 1]
                form = raw.FPDF_NewXObjectFromPage(doc, over, i)
                piece = form and raw.FPDF_NewFormObjectFromXObject(form)
                if not piece:
                    raise CopyProblem("文字加不到这个 PDF 上。")
                raw.FPDFPageObj_Transform(piece, 1, 0, 0, 1, *moved[i])
                raw.FPDFPage_InsertObject(page, piece)
                if not raw.FPDFPage_GenerateContent(page):
                    raise CopyProblem("文字加不到这个 PDF 上。")
                raw.FPDF_CloseXObject(form)
                page.close()
            doc.save(out)
        finally:
            over.close()
    except pdfium.PdfiumError:
        raise CopyProblem("这个 PDF 的结构很特别，加不上文字。") from None
    finally:
        layer.unlink(missing_ok=True)
    return {"pages": len(doc), "added": added, "had": had, "signed": raw.FPDF_GetSignatureCount(doc) > 0}


def check(source, out: Path, rows: list[dict], made: dict) -> None:
    """副本和原件逐页比：看上去一个像素都不差；加了字的页搜得到，第一行字在它该在的地方。"""
    import numpy as np
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    before, lines = open_pages(source), {p["page"]: p for p in rows}
    try:
        after = pdfium.PdfDocument(out)
    except pdfium.PdfiumError:
        raise CopyProblem("做出来的副本打不开，没有留下它。") from None
    try:
        after.init_forms()
        if len(after) != made["pages"]:
            raise CopyProblem("做出来的副本页数不对，没有留下它。")
        some = range(1, made["pages"] + 1, -(-made["pages"] // MAX_PAGES))   # 几千页的 PDF 只读了几页时，没动过的抽查三百页
        for number in sorted({*some, *made["added"]}):
            page = after[number - 1]
            if isinstance(before, Pdf):
                old = before.file[number - 1]
                scale = LOOK / max(1, *old.get_size())
                one, two = (np.asarray(p.render(scale=scale).to_pil().convert("RGB")) for p in (old, page))
                old.close()
                if one.shape != two.shape or (one != two).any():
                    raise CopyProblem("做出来的副本第 %d 页和原件看上去不一样，没有留下它。" % number)
            if number in made["added"]:
                _found(raw, page, lines[number], number)
            page.close()
    except pdfium.PdfiumError:
        raise CopyProblem("做出来的副本读不出来，没有留下它。") from None
    finally:
        after.close()
        before.close()


def _found(raw, page, row, number) -> None:
    import ctypes
    text, wanted = page.get_textpage(), ["".join(t[0].split()) for t in places(row)]
    try:
        chars = [(i, code) for i in range(text.count_chars()) if (code := raw.FPDFText_GetUnicode(text, i)) > 32]
        first = [ord(ch) for ch in wanted[0][:3]]
        at = next((chars[i][0] for i in range(len(chars)) if [code for _i, code in chars[i:i + len(first)]] == first), None)
        near, box, x, y = False, [ctypes.c_double() for _ in range(4)], ctypes.c_int(), ctypes.c_int()   # 左 右 下 上
        w, h = (n * FINE for n in row["size"])
        if at is not None and raw.FPDFText_GetCharBox(text, at, *box):
            raw.FPDF_PageToDevice(page, 0, 0, w, h, 0, (box[0].value + box[1].value) / 2, (box[2].value + box[3].value) / 2, x, y)
            for line in row["lines"]:   # 同样的字可能不止一行
                left, top, right, low = line["box"]
                loose = .01 + max(right - left, low - top) * .05
                near = near or "".join(clean(line["text"]).split())[:3] == wanted[0][:3] and left - loose <= x.value / w <= right + loose and top - loose <= y.value / h <= low + loose
        if not near or len(chars) < .9 * sum(map(len, wanted)):
            raise CopyProblem("副本第 %d 页的文字没有落在该在的地方，没有留下它。" % number)
    finally:
        text.close()
