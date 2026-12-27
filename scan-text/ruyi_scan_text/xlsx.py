"""写 .xlsx。只有这里用得到的：文字、数字、合并、底色、边框、行高列宽，和铺在格子上的图片。

组件带的 Python 里没有写表格的库，所以自己按 ECMA-376 写。同样的内容写出逐字节相同的文件。
文字都写成文字，等号开头的也不会变成公式。没有宏、公式、批注和外部链接。
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr
import zipfile

WHEN = (2026, 1, 1, 0, 0, 0)
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PARTS = "http://schemas.openxmlformats.org/package/2006/relationships"
DRAWN = "http://schemas.openxmlformats.org/drawingml/2006/"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
KIND = "application/vnd.openxmlformats-officedocument."
LETTER = 7          # 列宽的单位：一个数字在 Calibri 11 里宽 7 个像素
EMU = 9525          # 一个像素
TALLEST = 409.0     # Excel 的一行最高这么多磅
LONGEST = 32767     # 一格最多这么多字


def column(number: int) -> str:
    """0 → A，26 → AA。"""
    out = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        out = chr(65 + rest) + out
    return out


def clean(text: str) -> str:
    """去掉 XML 里不许有的字符。_x0041_ 这样的字，Excel 会当成 A，先拆开。"""
    text = re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text)[:LONGEST]
    return re.sub(r"_(?=x[0-9A-Fa-f]{4}_)", "_x005F_", text)


def sheet_name(text: str, taken=()) -> str:
    """工作表的名字最多 31 个字，不许有这几个符号，也不许重名。"""
    text = re.sub(r"[\[\]:*?/\\]", " ", clean(text)).strip().strip("'")[:31] or "1"
    name, n = text, 1
    while name.lower() in {t.lower() for t in taken}:
        n += 1
        name = text[:31 - len(" (%d)" % n)] + " (%d)" % n
    return name


class Book:
    """out 是还没有的文件。先说好有哪几张工作表、哪几张上有图片，再按次序一张张 add。用 with 打开，写完自己收尾。"""

    def __init__(self, out, sheets: list[tuple[str, bool]]):
        self.zip = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
        self.sheets, self.at, self.media, self.drawings = sheets, 0, 0, 0
        self.fonts, self.fills, self.borders, self.formats, self.styles = [], [], [], [], []
        self.style()   # 第 0 种：什么也没说的格子
        numbers = [n for n, (_name, pictures) in enumerate(sheets, 1) if pictures]
        self._put("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                  '<Default Extension="xml" ContentType="application/xml"/><Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/xl/workbook.xml" ContentType="%sspreadsheetml.sheet.main+xml"/>'
                  '<Override PartName="/xl/styles.xml" ContentType="%sspreadsheetml.styles+xml"/>%s%s</Types>' % (
                      KIND, KIND, "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="%sspreadsheetml.worksheet+xml"/>' % (n, KIND) for n in range(1, len(sheets) + 1)),
                      "".join('<Override PartName="/xl/drawings/drawing%d.xml" ContentType="%sdrawing+xml"/>' % (n, KIND) for n in range(1, len(numbers) + 1))))
        self._links("_rels/.rels", [("officeDocument", "xl/workbook.xml")])
        self._put("xl/workbook.xml", '<workbook xmlns="%s" xmlns:r="%s"><bookViews><workbookView/></bookViews><sheets>%s</sheets></workbook>' % (
            MAIN, LINKS, "".join('<sheet name=%s sheetId="%d" r:id="rId%d"/>' % (quoteattr(name), n, n) for n, (name, _pictures) in enumerate(sheets, 1))))
        self._links("xl/_rels/workbook.xml.rels", [*(("worksheet", "worksheets/sheet%d.xml" % n) for n in range(1, len(sheets) + 1)), ("styles", "styles.xml")])

    def __enter__(self):
        return self

    def __exit__(self, kind, _exc, _trace) -> None:
        try:
            if kind is None:
                self._finish()
        finally:
            self.zip.close()

    def _put(self, name: str, data) -> None:
        info = zipfile.ZipInfo(name, WHEN)
        info.compress_type, info.external_attr = zipfile.ZIP_STORED if name.endswith(".jpeg") else zipfile.ZIP_DEFLATED, 0o644 << 16
        self.zip.writestr(info, HEAD + data if isinstance(data, str) else data)

    def _links(self, name: str, targets) -> None:
        self._put(name, '<Relationships xmlns="%s">%s</Relationships>' % (PARTS, "".join('<Relationship Id="rId%d" Type="%s/%s" Target="%s"/>' % (n, LINKS, kind, to) for n, (kind, to) in enumerate(targets, 1))))

    def style(self, *, size=11, bold=False, colour="000000", fill="", border="", wrap=False, across="", down="", shown="") -> int:
        """一种样子，回它的编号。colour、fill、border 是 RRGGBB；shown 是数字的显示格式。"""
        def among(rows, value):
            if value not in rows:
                rows.append(value)
            return rows.index(value)
        # Calibri 没有汉字，Excel 会自己找一个有的来补
        font = among(self.fonts, '<font>%s<sz val="%g"/><color rgb="FF%s"/><name val="Calibri"/><family val="2"/></font>' % ("<b/>" if bold else "", size, colour))
        if not self.fills:   # 头两种是规定好的
            self.fills += ['<fill><patternFill patternType="none"/></fill>', '<fill><patternFill patternType="gray125"/></fill>']
        filled = among(self.fills, '<fill><patternFill patternType="solid"><fgColor rgb="FF%s"/><bgColor indexed="64"/></patternFill></fill>' % fill) if fill else 0
        among(self.borders, "<border><left/><right/><top/><bottom/><diagonal/></border>")
        edge = among(self.borders, "<border>%s<diagonal/></border>" % "".join('<%s style="thin"><color rgb="FF%s"/></%s>' % (side, border, side) for side in ("left", "right", "top", "bottom"))) if border else 0
        shown = 0 if not shown else 164 + among(self.formats, shown)
        place = "".join(' %s="%s"' % (k, v) for k, v in (("horizontal", across), ("vertical", down), ("wrapText", "1" if wrap else "")) if v)
        return among(self.styles, '<xf numFmtId="%d" fontId="%d" fillId="%d" borderId="%d" xfId="0"%s%s%s%s%s' % (
            shown, font, filled, edge, ' applyNumberFormat="1"' if shown else "", ' applyFont="1"' if font else "", ' applyFill="1"' if filled else "", ' applyBorder="1"' if edge else "",
            ' applyAlignment="1"><alignment%s/></xf>' % place if place else "/>"))

    def add(self, widths: list[float], rows: list[tuple], merged=(), pictures=(), still=0) -> None:
        """下一张工作表。widths：每列几个像素。rows：[(几磅高, {第几列: (内容, 样子)})]。内容是文字，或者写成 ("n", "12.50") 的数字，或者 None。
        merged：[(行, 列, 占几行, 占几列)]。pictures：[(JPEG, (从第几行, 到第几行), 占几列, 说明)]，从 A 列铺起，跟着格子伸缩。
        still：往下翻的时候，上面这么多行不动。"""
        cells = []
        for r, (tall, row) in enumerate(rows, 1):
            inside = []
            for c, (content, look) in sorted(row.items()):
                place = '<c r="%s%d" s="%d"' % (column(c), r, look)
                if content is None or content == "":
                    inside.append(place + "/>")
                elif isinstance(content, tuple):
                    inside.append(place + "><v>%s</v></c>" % content[1])
                else:
                    inside.append(place + ' t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % escape(clean(content)))
            cells.append('<row r="%d" ht="%.2f" customHeight="1">%s</row>' % (r, min(TALLEST, max(1, tall)), "".join(inside)))
        self.at += 1
        self._put("xl/worksheets/sheet%d.xml" % self.at, '<worksheet xmlns="%s" xmlns:r="%s"><sheetViews><sheetView%s workbookViewId="0">%s</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>%s<sheetData>%s</sheetData>%s%s%s</worksheet>' % (
            MAIN, LINKS, ' tabSelected="1"' if self.at == 1 else "", '<pane ySplit="%d" topLeftCell="A%d" activePane="bottomLeft" state="frozen"/>' % (still, still + 1) if still else "",
            "<cols>%s</cols>" % "".join('<col min="%d" max="%d" width="%.4f" customWidth="1"/>' % (n, n, min(255, w / LETTER)) for n, w in enumerate(widths, 1)) if widths else "", "".join(cells),
            '<mergeCells count="%d">%s</mergeCells>' % (len(merged), "".join('<mergeCell ref="%s%d:%s%d"/>' % (column(c), r + 1, column(c + w - 1), r + h) for r, c, h, w in merged)) if merged else "",
            '<pageMargins left="0.5" right="0.5" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>', '<drawing r:id="rId1"/>' if pictures else ""))
        if pictures:
            self._drawing(widths, rows, pictures)

    def _drawing(self, widths, rows, pictures) -> None:
        self.drawings += 1
        self._links("xl/worksheets/_rels/sheet%d.xml.rels" % self.at, [("drawing", "../drawings/drawing%d.xml" % self.drawings)])
        anchors, targets = [], []
        for n, (data, (first, last), columns, said) in enumerate(pictures, 1):
            self.media += 1
            self._put("xl/media/image%d.jpeg" % self.media, data)
            targets.append(("image", "../media/image%d.jpeg" % self.media))
            corner = "<xdr:col>%d</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>%d</xdr:row><xdr:rowOff>0</xdr:rowOff>"
            anchors.append('<xdr:twoCellAnchor><xdr:from>%s</xdr:from><xdr:to>%s</xdr:to><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="%d" name="%d" descr=%s/><xdr:cNvPicPr/></xdr:nvPicPr>'
                           '<xdr:blipFill><a:blip r:embed="rId%d"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill><xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
                           '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:twoCellAnchor>' % (
                               corner % (0, first), corner % (columns, last), n + 1, n, quoteattr(clean(said)), n, sum(widths[:columns]) * EMU, sum(tall for tall, _row in rows[first:last]) * EMU * 4 / 3))
        self._put("xl/drawings/drawing%d.xml" % self.drawings, '<xdr:wsDr xmlns:xdr="%sspreadsheetDrawing" xmlns:a="%smain" xmlns:r="%s">%s</xdr:wsDr>' % (DRAWN, DRAWN, LINKS, "".join(anchors)))
        self._links("xl/drawings/_rels/drawing%d.xml.rels" % self.drawings, targets)

    def _finish(self) -> None:
        if self.at != len(self.sheets) or self.drawings != sum(pictures for _name, pictures in self.sheets):
            raise ValueError("说好的工作表没有写齐")
        listed = lambda name, rows: '<%s count="%d">%s</%s>' % (name, len(rows), "".join(rows), name)  # noqa: E731
        formats = ['<numFmt numFmtId="%d" formatCode=%s/>' % (164 + n, quoteattr(f)) for n, f in enumerate(self.formats)]
        self._put("xl/styles.xml", '<styleSheet xmlns="%s">%s%s%s%s<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>%s'
                  '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % (
                      MAIN, listed("numFmts", formats) if formats else "", listed("fonts", self.fonts), listed("fills", self.fills), listed("borders", self.borders), listed("cellXfs", self.styles)))
