"""可搜索的 PDF：看上去和原来一样，认出来的字看不见地压在页面上，看 PDF 的程序就能查找和复制。

原件是 PDF：每一页原样留着，只在上面加一层字；本来就有文字的页不动。原件是图片：图片原样放进新的 PDF。
做完以后逐页核对：样子和原来一不一样，字在不在该在的地方。有一条不对就不交出去。"""
from __future__ import annotations

from collections import Counter
import contextlib
import io
import math
import os
from pathlib import Path
import re
import struct
import unicodedata
import zlib

from .pages import MAX_PAGES, FileProblem, Images, Pdf, Photo, open_pages

LOOK, FINER = 700, 1400   # 核对样子时，长边画成这么多像素：PDF 逐点比，图片要比得细一点
FULL = 100_000_000   # 图片放进副本时不缩小，除非比这还大。A1 的图纸按 300 dpi 是 7000 万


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
        self.out, self.at, self.length, self.pages, self.shape = out, [], 0, [], 0
        self._write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        self.catalog, self.tree = self.reserve(), self.reserve()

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

    @staticmethod
    def words(lines, codes: dict) -> bytes:
        """看不见的几行字。lines：[(文字, 起点, 终点, 往上一个字高的地方)]，都是页面自己的坐标。

        开头那几个 0 和 100：原来的页面可能留着自己的字距、字宽，不改回来，后面的字会越排越远。"""
        out = []
        for text, start, end, up in lines:
            wide = sum(width(ch) for ch in text) / 1000
            a, b = ((end[i] - start[i]) / wide for i in (0, 1))
            c, d = (up[i] - start[i] for i in (0, 1))
            out.append("%.5f %.5f %.5f %.5f %.3f %.3f Tm<%s>Tj" % (a, b, c, d, *start, "".join("%04X" % codes[ch] for ch in text)))
        return ("q BT 3 Tr 0 Tc 0 Tw 100 Tz 0 Ts/F 1 Tf\n%s\nET Q" % "\n".join(out)).encode()

    def font(self, letters: list[str]) -> int:
        """这一页用到的字，半宽的排在前面。每页一份、只装这一页的：合到原件上时，每一页都会带走一整份，几百页共用一份就又慢又大。"""
        if not self.shape:
            shape = blank_font()
            shape = self.stream("/Filter/FlateDecode/Length1 %d" % len(shape), zlib.compress(shape))
            self.shape = self.put(b"<</Type/FontDescriptor/FontName/RuyiScanText/Flags 4/FontBBox[0 -200 1000 800]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 800/StemV 80/FontFile2 %d 0 R>>" % shape)
        half = sum(width(ch) == 500 for ch in letters)
        rows = ["<%04X><%s>" % (n, ch.encode("utf-16-be").hex()) for n, ch in enumerate(letters, 1)]
        known = "".join("%d beginbfchar\n%s\nendbfchar\n" % (len(part), "\n".join(part)) for part in (rows[i:i + 100] for i in range(0, len(rows), 100)))
        meaning = self.stream("/Filter/FlateDecode", zlib.compress((
            "/CIDInit/ProcSet findresource begin 12 dict begin begincmap/CIDSystemInfo<</Registry(Adobe)/Ordering(UCS)/Supplement 0>>def/CMapName/Ruyi def/CMapType 2 def\n"
            "1 begincodespacerange\n<0000><FFFF>\nendcodespacerange\n" + known + "endcmap CMapName currentdict/CMap defineresource pop end end").encode()))
        shapes = self.stream("/Filter/FlateDecode", zlib.compress(b"\0\0" + b"\0\2" * half + b"\0\1" * (len(letters) - half)))
        child = self.put(b"<</Type/Font/Subtype/CIDFontType2/BaseFont/RuyiScanText/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor %d 0 R/CIDToGIDMap %d 0 R/DW 1000%s>>" % (
            self.shape, shapes, b"/W[1 %d 500]" % half if half else b""))
        return self.put(b"<</Type/Font/Subtype/Type0/BaseFont/RuyiScanText/Encoding/Identity-H/DescendantFonts[%d 0 R]/ToUnicode %d 0 R>>" % (child, meaning))

    def page(self, box, lines, picture: int = 0, turn: int = 0) -> None:
        """box 是 (左, 下, 右, 上)。picture 是整页的图片，turn 是看的时候要顺时针转多少度。"""
        w, h = box[2:]
        put = {0: (w, 0, 0, h, 0, 0), 90: (0, -h, w, 0, 0, h), 180: (-w, 0, 0, -h, w, h), 270: (0, h, -w, 0, w, 0)}[turn]
        draw = b"q %.3f %.3f %.3f %.3f %.3f %.3f cm/P Do Q\n" % put if picture else b""
        letters = sorted({ch for line in lines for ch in line[0]}, key=lambda ch: (width(ch), ch))
        font = b"/Font<</F %d 0 R>>" % self.font(letters) if letters else b""
        content = self.stream("/Filter/FlateDecode", zlib.compress(draw + (self.words(lines, {ch: n for n, ch in enumerate(letters, 1)}) if lines else b"")))
        self.pages.append(self.put(b"<</Type/Page/Parent %d 0 R/MediaBox[%.3f %.3f %.3f %.3f]/Resources<<%s%s>>/Contents %d 0 R>>" % (
            self.tree, *box, font, b"/XObject<</P %d 0 R>>" % picture if picture else b"", content)))

    def close(self) -> None:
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

    page 里只有框住这一行的长方形，和整页转了多少（turned）、歪了多少（tilt）；字的方向由这两个数算出来。
    又高又窄的是竖着的一行，从上往下排。坏掉的一页没有大小，也没有字。"""
    if page.get("problem"):
        return []
    (w, h), a = page["size"], math.radians(page.get("tilt", 0))
    level = {0: (math.cos(a), math.sin(a)), 90: (-math.sin(a), math.cos(a)), 180: (-math.cos(a), -math.sin(a)), 270: (math.sin(a), -math.cos(a))}[page.get("turned", 0)]
    out = []
    for line in page["lines"]:
        text = clean(line["text"])
        left, top, right, low = (v * n for v, n in zip(line["box"], (w, h, w, h)))
        if not text or right <= left or low <= top:
            continue
        long, high = (low - top, right - left) if page.get("turned", 0) in (90, 270) else (right - left, low - top)
        along = level
        if high > 2 * long and len(text) > 1:
            along, long, high = (-level[1], level[0]), high, long
        down = (-along[1], along[0])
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
    if bad := [p["page"] for p in rows if p.get("problem")]:
        raise CopyProblem("第 %d 页坏了，这个文件做不了副本。" % bad[0])
    book = open_pages(source)
    try:
        return _over(book, rows, out) if isinstance(book, Pdf) else _pictures(book, source, rows, out)
    except (CopyProblem, FileProblem) as exc:
        with contextlib.suppress(OSError):
            out.unlink(missing_ok=True)
        raise CopyProblem(str(exc)) from None
    finally:
        book.close()


# ── 原件是图片 ──────────────────────────────────────────────

TURNS = {1: 0, 3: 180, 6: 90, 8: 270}   # 手机照片的附注：看的时候要顺时针转多少。另外四种还要照镜子，没有手机这样写


MARK = re.compile(rb"\xff+[^\x00\xff\xd0-\xd7]")   # 画面的数据里只会有 FF 00 和 FF D0 到 FF D7，别的都是下一段的开头


def bare(data: bytes) -> bytes:
    """照片去掉附带的说明（拍摄地点、时间、手机型号、小图），画面结束以后跟着的也不要（有的手机在那里放一小段录像或另一张照片）：
    用户把副本发给别人时，想不到它们还在里面。画面的数据一个字节都不动。"""
    out, at = [data[:2]], 2
    while True:
        while data[at + 1] == 0xFF:
            at += 1
        kind = data[at + 1]
        if data[at] != 0xFF:
            raise ValueError("not a JPEG")
        if kind == 0xD9:
            return b"".join(out) + b"\xff\xd9"
        end = at + 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
        if kind == 0xE0 and data[at + 4:at + 9] == b"JFIF\0":   # 说明颜色怎么存的这两种留下，JFIF 里的小图不要
            out.append(b"\xff\xe0\0\x10" + data[at + 4:at + 16] + b"\0\0")
        elif not (0xE0 <= kind <= 0xEF or kind == 0xFE) or kind == 0xEE and data[at + 4:at + 9] == b"Adobe":
            out.append(data[at:end])
        at = end
        if kind == 0xDA:
            after = MARK.search(data, at)
            if not after:
                raise ValueError("the picture has no end")
            out.append(data[at:after.start()])
            at = after.end() - 2


def _pictures(book: Images | Photo, source, rows, out: Path) -> dict:
    wanted = {p["page"]: p for p in rows if places(p)}
    if not wanted:
        raise CopyProblem("没有认出文字，加不了。")
    with open(out, "wb") as fh:
        pdf = Writer(fh)
        for number in range(1, book.count + 1):
            head, data, (w, h), dpi, turn = _picture(book, source, number)
            across, up = (72 / n for n in dpi)
            to = lambda p, x=across, y=up, tall=h: (p[0] * x, (tall - p[1]) * y)  # noqa: E731
            lines = places({**wanted[number], "size": (w, h)}) if number in wanted else []
            pdf.page((0, 0, w * across, h * up), [(t, to(a), to(b), to(c)) for t, a, b, c in lines], pdf.stream("/Type/XObject/Subtype/Image" + head, data), turn)
        pdf.close()
        fh.flush()
        os.fsync(fh.fileno())
    return {"pages": book.count, "added": sorted(wanted), "had": [], "signed": False}


def _picture(book: Images | Photo, source, number: int):
    """一张图片怎样放进 PDF：(说明, 数据, 看上去的大小, 横竖每英寸各多少像素, 要转多少)。照片的画面原样放进去，别的不丢像素地存。"""
    if isinstance(book, Photo):   # PDF 不认 HEIC 的压缩，不丢像素地存又要大十来倍
        image, jpeg = book.page(number, FULL), io.BytesIO()
        image.save(jpeg, "JPEG", quality=92, subsampling=0)
        return "/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode" % image.size, jpeg.getvalue(), image.size, _dpi(image.size, None), 0
    turn = TURNS.get(book.image.getexif().get(0x112, 1))
    if book.image.format in ("JPEG", "MPO") and book.image.mode in ("RGB", "L") and turn is not None:
        try:
            source.seek(0)
            data = bare(source.read())
            size = book.image.size[::-1] if turn in (90, 270) else book.image.size
            return "/Width %d/Height %d/ColorSpace/%s/BitsPerComponent 8/Filter/DCTDecode" % (*book.image.size, "DeviceGray" if book.image.mode == "L" else "DeviceRGB"), data, size, _dpi(size, book.image, turn in (90, 270)), turn
        except (ValueError, IndexError, struct.error):
            pass   # 结构很特别的照片：照别的图片那样存
    image = book.page(number, FULL, True)
    whole, over = book.image.size, book.image.getexif().get(0x112, 1) in (5, 6, 7, 8)
    dpi = [n * now / before for n, now, before in zip(_dpi(whole[::-1] if over else whole, book.image, over), image.size, whole[::-1] if over else whole)]   # 缩小过的话，纸还是那么大
    if book.image.mode == "1":
        image = image.convert("1", dither=0) if set(c for _n, c in image.getcolors(2) or ((0, None),)) <= {(0, 0, 0), (255, 255, 255)} else image.convert("L")
    elif book.image.mode == "L" or book.image.mode.startswith("I"):
        image = image.convert("L")
    png = io.BytesIO()
    image.save(png, "PNG")
    data, at, body = png.getvalue(), 8, []
    while at < len(data):   # PNG 里的数据原样就是 PDF 认得的压缩格式
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body += [data[at + 8:at + 8 + length]] if kind == b"IDAT" else []
        at += length + 12
    colours, bits = {"1": (1, 1), "L": (1, 8), "RGB": (3, 8)}[image.mode]
    head = "/Width %d/Height %d/ColorSpace/%s/BitsPerComponent %d/Filter/FlateDecode/DecodeParms<</Predictor 15/Colors %d/BitsPerComponent %d/Columns %d>>" % (
        *image.size, "DeviceRGB" if colours == 3 else "DeviceGray", bits, colours, bits, image.width)
    return head, b"".join(body), image.size, dpi, 0


def _dpi(size, image, over=False) -> list[float]:
    """横竖每英寸各多少像素。传真两个数不一样。没有写，或者写的是屏幕的 72：长边当作一张 A4。"""
    try:
        both = [float(n) for n in image.info["dpi"][:2]]
    except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError):
        both = []
    if len(both) == 2 and all(72 < n <= 1200 for n in both):
        return both[::-1] if over else both
    return [max(size) / 11.69] * 2


# ── 原件是 PDF ──────────────────────────────────────────────

FINE = 16   # 换算位置时，一个像素再分这么多份


class _Out:
    """PDFium 存盘时写不进去也不说，做出半份来。这里替它记着。"""

    def __init__(self, fh):
        self.fh, self.error = fh, None

    def write(self, data) -> int:
        try:
            if not self.error:
                self.fh.write(data)
        except OSError as exc:
            self.error = exc
        return len(data)


def _lacking(raw, page, row) -> list[tuple]:
    """这一页还搜不到的那几行。只看这一行自己的位置上原来有没有这些字：别处碰巧有同样的字，不算。

    扫描软件藏过一层字的，电子签名服务在页眉写了一行的，那几行都不再加，不然查找时每个词会出现两次。
    原来的每个字照这一行的方向量：离行首多远、比行高多少。歪着的页面上，相邻的行才不会混进来。"""
    import ctypes
    lines, text, had = places(row), page.get_textpage(), []
    box, x, y = [ctypes.c_double() for _ in range(4)], ctypes.c_int(), ctypes.c_int()   # 左 右 下 上
    w, h = (n * FINE for n in row["size"])
    try:
        for i in range(text.count_chars() if lines else 0):
            ch = chr(raw.FPDFText_GetUnicode(text, i))
            if ch.strip() and raw.FPDFText_GetCharBox(text, i, *box) and raw.FPDF_PageToDevice(page, 0, 0, w, h, 0, (box[0].value + box[1].value) / 2, (box[2].value + box[3].value) / 2, x, y):
                had.append((ch, x.value / FINE, y.value / FINE))
    finally:
        text.close()

    def there(line) -> bool:
        words, start, end, up = line
        long, high = math.dist(start, end), math.dist(start, up)
        along, tall = ([(p[i] - start[i]) / n for i in (0, 1)] for p, n in ((end, long), (up, high)))
        key = Counter("".join(words.split()))
        here = Counter(ch for ch, px, py in had if -.5 * high < (px - start[0]) * along[0] + (py - start[1]) * along[1] < long + .5 * high
                       and -.35 < ((px - start[0]) * tall[0] + (py - start[1]) * tall[1]) / high < .95)   # 字的中心在起点往上三成左右
        return (here & key).total() >= .5 * key.total()
    return [line for line in lines if not there(line)]


def _own(page) -> str:
    text = page.get_textpage()
    try:
        return "".join(text.get_text_range().split())
    finally:
        text.close()


def _over(book: Pdf, rows, out: Path) -> dict:
    import ctypes
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = book.file
    if raw.FPDF_GetSecurityHandlerRevision(doc) != -1:
        raise CopyProblem("这个 PDF 设了权限保护，不改动它。")
    for number in range(1, len(doc) + 1):   # 有一页打不开的 PDF，改动别的页也会让 PDFium 倒下
        try:
            doc[number - 1].close()
        except pdfium.PdfiumError:
            raise CopyProblem("第 %d 页坏了，这个文件做不了副本。" % number) from None
    layer, added, had = out.with_suffix(".layer"), [], []
    try:
        with open(layer, "wb") as fh:
            pdf = Writer(fh)
            for row in rows:
                if not places(row):
                    continue
                page = doc[row["page"] - 1]
                own, lines = _own(page), _lacking(raw, page, row)
                if not lines:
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
                pdf.page((0, 0, max(p[0] for p in corners) - left, max(p[1] for p in corners) - low), [(t, here(a), here(b), here(c)) for t, a, b, c in lines])
                added.append((row["page"], left, low, own))
                page.close()
            pdf.close()
        if not added:
            raise CopyProblem("每一页本来就有文字，原件已经可以搜索，不用再做。" if had else "没有认出文字，加不了。")
        over = pdfium.PdfDocument(layer)
        try:
            for i, (number, left, low, own) in enumerate(added):
                page = doc[number - 1]
                if _own(page) != own:   # 同一页在文件里排了两次：前面那次已经加过了
                    page.close()
                    continue
                form = raw.FPDF_NewXObjectFromPage(doc, over, i)
                piece = form and raw.FPDF_NewFormObjectFromXObject(form)
                if not piece:
                    raise CopyProblem("文字加不到这个 PDF 上。")
                raw.FPDFPageObj_Transform(piece, 1, 0, 0, 1, left, low)
                raw.FPDFPage_InsertObject(page, piece)
                if not raw.FPDFPage_GenerateContent(page):
                    raise CopyProblem("文字加不到这个 PDF 上。")
                raw.FPDF_CloseXObject(form)
                page.close()
            with open(out, "wb") as fh:
                doc.save(place := _Out(fh))
                if place.error:
                    raise place.error
                fh.flush()
                os.fsync(fh.fileno())
        finally:
            over.close()
    except pdfium.PdfiumError:
        raise CopyProblem("这个 PDF 的结构很特别，加不上文字。") from None
    finally:
        with contextlib.suppress(OSError):
            layer.unlink(missing_ok=True)
    return {"pages": len(doc), "added": [a[0] for a in added], "had": had, "signed": raw.FPDF_GetSignatureCount(doc) > 0}


def check(source, out: Path, rows: list[dict], made: dict) -> None:
    """副本和原件逐页比。PDF 要一个像素都不差；图片换过存法，一小格一小格地比深浅。加了字的页，每行字的头和尾都要在它该在的地方。"""
    import numpy as np
    from PIL import Image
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
            seen = lambda p, long: p.render(scale=long / max(1, *p.get_size())).to_pil().convert("RGB")  # noqa: E731
            added = []
            if isinstance(before, Pdf):
                old = before.file[number - 1]
                one, two = np.asarray(seen(old, LOOK)), np.asarray(seen(page, LOOK))
                if number in made["added"]:
                    added = _lacking(raw, old, lines[number])
                old.close()
                same = one.shape == two.shape and not (one != two).any()
            else:
                one = before.page(number, FINER * FINER, True) if isinstance(before, Images) else before.page(number, FINER * FINER)
                fields = max(2, min(160, max(one.size) // 8))   # 每格至少八个点：再小，放大、缩小的办法不同就看得出来了
                rough = [max(1, round(n * fields / max(one.size))) for n in one.size]
                one, two = (np.asarray(im.resize(rough, Image.BOX)).astype(int) for im in (one, seen(page, FINER)))
                same = abs(one - two).max() <= 60   # 量过：原样的最多差 26，涂掉一行字的差 95
                if number in made["added"]:
                    added = places(lines[number])
            if not same:
                raise CopyProblem("做出来的副本第 %d 页和原件看上去不一样，没有留下它。" % number)
            if added:
                _found(raw, page, added, lines[number]["size"], number)
            page.close()
    except pdfium.PdfiumError:
        raise CopyProblem("做出来的副本读不出来，没有留下它。") from None
    except FileProblem as exc:
        raise CopyProblem(str(exc)) from None
    finally:
        after.close()
        before.close()


def plain(codes) -> list[int]:
    """只留下比得了的：空白和连字符不算，PDFium 会把一行末尾的连字符换成别的。两个半边凑成的字拆开，它有时合着回有时拆着回。"""
    text = "".join(chr(c) for c in codes if c > 32 and c not in (0x2D, 0xA0, 0xAD, 0x2010, 0x2011, 0x3000, 0xFFFE, 0xFFFF))
    data = text.encode("utf-16-le", "surrogatepass")
    return list(struct.unpack("<%dH" % (len(data) // 2), data))


def _found(raw, page, added, size, number) -> None:
    import ctypes
    text, lines = page.get_textpage(), [(line, plain(map(ord, line[0]))) for line in added]
    lines = [(line, codes) for line, codes in lines if codes]
    pack = lambda codes: struct.pack("<%dH" % len(codes), *codes)  # noqa: E731
    try:
        chars = [(unit, i) for i in range(text.count_chars()) for unit in plain([raw.FPDFText_GetUnicode(text, i)])]
        whole, box, x, y = pack([unit for unit, _i in chars]), [ctypes.c_double() for _ in range(4)], ctypes.c_int(), ctypes.c_int()   # 左 右 下 上
        w, h = (n * FINE for n in size)

        def near(at: int, wanted) -> bool:
            """第几个字的中心，是不是在图上的这个地方附近。"""
            return bool(raw.FPDFText_GetCharBox(text, chars[at][1], *box)) and bool(raw.FPDF_PageToDevice(
                page, 0, 0, w, h, 0, (box[0].value + box[1].value) / 2, (box[2].value + box[3].value) / 2, x, y)) and math.dist((x.value / FINE, y.value / FINE), wanted[:2]) <= wanted[2]

        def there(line, codes) -> bool:
            words, start, end, up = line
            total, loose = sum(map(width, words)), .02 * max(size) + .6 * math.dist(start, up)
            first, last = (next(ch for ch in some if plain([ord(ch)])) for some in (words, words[::-1]))
            head, tail = sum(map(width, words[:words.index(first)])) + width(first) / 2, total - sum(map(width, words[words.rindex(last) + 1:])) - width(last) / 2
            spot = lambda part: tuple(start[i] + (end[i] - start[i]) * part / total + (up[i] - start[i]) * .4 for i in (0, 1)) + (loose,)  # noqa: E731
            at = whole.find(needle := pack(codes))
            while at >= 0:   # 同样的字可能不止一处
                if at % 2 == 0 and near(at // 2, spot(head)) and near(at // 2 + len(codes) - 1, spot(tail)):
                    return True
                at = whole.find(needle, at + 1)
            return False
        if sum(there(*one) for one in lines) < .9 * len(lines):
            raise CopyProblem("副本第 %d 页的文字没有落在该在的地方，没有留下它。" % number)
    finally:
        text.close()
