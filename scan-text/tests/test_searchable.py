"""可搜索的 PDF：看上去一样，字在该在的地方，做不好就不交出去。"""
import ctypes
import hashlib
import io
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from . import helpers  # noqa: F401 - 让组件找得到
import numpy as np
from PIL import Image, ImageDraw
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from ruyi_scan_text import pages, searchable
from ruyi_scan_text.lines import around
from ruyi_scan_text.pages import FileProblem, open_pages
from . import heic
from ruyi_scan_text.searchable import CopyProblem, bare, blank_font, check, make, places
from ruyi_scan_text.see import back
from .test_pages import pdf as small_pdf

FIRST, SECOND = "合计 66,560.59 元", "Straße №7 漢字かな™😀 (a\\b)"


def page_of(size, turned=0, tilt=0.0, number=1, texts=(FIRST, SECOND)):
    """一页的识别结果，和真的识别一样算位置：先有摆正以后的位置，再换回原图。回 (行, 每行摆正后的四个角换回原图以后的样子)。"""
    w, h = size
    upright = (h, w) if turned in (90, 270) else (w, h)
    lines, quads = [], []
    for i, text in enumerate(texts):
        left, top, right, low = upright[0] * .2, upright[1] * (.3 + .2 * i), upright[0] * .7, upright[1] * (.3 + .2 * i) + max(8, upright[1] * .03)
        quad = back([[left, top], [right, top], [right, low], [left, low]], tilt, turned, upright, size)
        lines.append({"text": text, "box": around(quad, size), "confidence": .99, "break": "line"})
        quads.append(quad)
    return {"page": number, "size": list(size), "turned": turned, "tilt": tilt, "lines": lines}, quads


def seen(page, size):
    """每个字的 (字, 中心在图上的位置)。"""
    text, out, box = page.get_textpage(), [], [ctypes.c_double() for _ in range(4)]
    x, y = ctypes.c_int(), ctypes.c_int()
    for i in range(text.count_chars()):
        ch = chr(raw.FPDFText_GetUnicode(text, i))
        if ch.strip() and raw.FPDFText_GetCharBox(text, i, *box):
            raw.FPDF_PageToDevice(page, 0, 0, size[0] * 16, size[1] * 16, 0, (box[0].value + box[1].value) / 2, (box[2].value + box[3].value) / 2, x, y)
            out.append((ch, (x.value / 16, y.value / 16)))
    return out


def picture(size, mode="RGB"):
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    for i in range(12):
        draw.line([(size[0] * .1, size[1] * i / 12), (size[0] * .8, size[1] * (i + .4) / 12)], fill=(20 * i, 10, 200 - 15 * i), width=5)
    draw.rectangle([size[0] * .1, size[1] * .1, size[0] * .3, size[1] * .15], fill="black")
    return image.convert(mode)


class Area(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="副本 测试-", ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        self.base = Path(area.name)
        self.out = self.base / "searchable.pdf"

    def copy(self, source, rows):
        made = make(source, rows, self.out)
        check(source, self.out, rows, made)
        self.assertEqual([p.name for p in self.base.iterdir()], ["searchable.pdf"], "nothing is left beside it")
        return made, pdfium.PdfDocument(self.out)

    def right_place(self, page, size, quads, texts=(FIRST, SECOND)):
        """第一个和最后一个字都在那一行的两头，所以方向和长短也对。"""
        chars = seen(page, size)
        for text, quad in zip(texts, quads):
            bare = [ch for ch in text if ch.strip()]
            whole = "".join(ch for ch, _at in chars)
            at = whole.find("".join(bare[:3]))
            self.assertGreaterEqual(at, 0, whole)
            start, end, middle = (quad[0] + quad[3]) / 2, (quad[1] + quad[2]) / 2, max(size) * .035
            self.assertLess(math.dist(chars[at][1], start), middle, text)
            last = whole.find("".join(bare[-3:])) + 2
            self.assertLess(math.dist(chars[last][1], end), middle, text)


class TestPdf(Area):
    def scan(self, size=(1240, 1754), count=1, **more):
        out = io.BytesIO()
        sheets = [picture(size) for _ in range(count)]
        sheets[0].save(out, "PDF", save_all=True, append_images=sheets[1:], resolution=150, **more)
        return out

    def test_the_words_lie_where_they_are_seen_however_the_page_was_scanned(self):
        for turned in (0, 90, 180, 270):
            for tilt in (0.0, 4.0, -12.0):
                with self.subTest(turned=turned, tilt=tilt):
                    source, size = self.scan(), (1654, 2339)   # 图是按 200 dpi 画的，和原来的 150 不一样
                    row, quads = page_of(size, turned, tilt)
                    made, copy = self.copy(source, [row])
                    self.assertEqual(made, {"pages": 1, "added": [1], "had": [], "signed": False})
                    self.right_place(copy[0], size, quads)
                    copy.close()

    def test_a_tilted_line_is_as_long_and_as_high_as_it_was(self):
        """框比歪着的字高得多，字不能跟着变高、变长。"""
        for turned in (0, 90, 180, 270):
            for tilt in (-12.0, 5.0, 14.0):
                size = (2339, 1654) if turned in (90, 270) else (1654, 2339)
                row, quads = page_of(size, turned, tilt)
                for (_text, start, end, up), quad in zip(places(row), quads):
                    self.assertAlmostEqual(math.dist(start, end), math.dist(quad[0], quad[1]), delta=12)
                    self.assertAlmostEqual(math.dist(start, up), math.dist(quad[0], quad[3]), delta=6)
                    middle = [(quad[0][i] + quad[3][i]) / 2 for i in (0, 1)]
                    self.assertLess(math.dist(start, middle), .35 * math.dist(quad[0], quad[3]) + 6)

    def test_pages_with_their_own_rotation_and_cropping(self):
        body = b"1 0 0 rg 60 60 40 30 re f 0 0 1 rg 200 100 30 60 re f"
        for rotate in (0, 90, 180, 270):
            for extra in (b"", b"/CropBox[40 30 260 190]", b"/CropBox[-500 -500 900 900]"):
                with self.subTest(rotate=rotate, extra=extra):
                    source = small_pdf(body, rotate=rotate, page=extra)
                    book = open_pages(source)
                    size = book.page(1).size
                    book.close()
                    row, quads = page_of(size)
                    _made, copy = self.copy(source, [row])
                    self.right_place(copy[0], size, quads)
                    copy.close()

    def test_a_page_that_leaves_its_drawing_in_disorder(self):
        """有的程序写完内容不还原坐标：后面加的东西会跟着缩小、转走。"""
        source = small_pdf(b"q .5 0 0 .5 40 40 cm 1 0 0 rg 10 10 90 60 re f .3 0 0 .3 5 5 cm")
        book = open_pages(source)
        size = book.page(1).size
        book.close()
        row, quads = page_of(size)
        _made, copy = self.copy(source, [row])
        self.right_place(copy[0], size, quads)
        copy.close()

    def test_every_page_and_only_the_pages_that_were_read(self):
        source = self.scan(count=5)
        before = hashlib.sha256(source.getvalue()).hexdigest()
        rows = [page_of((1654, 2339), number=n, texts=("第%d页的字" % n,))[0] for n in (2, 3, 5)]
        rows[1]["lines"] = []   # 空白页
        made, copy = self.copy(source, rows)
        self.assertEqual(made, {"pages": 5, "added": [2, 5], "had": [], "signed": False})
        self.assertEqual([p.get_textpage().get_text_range() for p in copy], ["", "第2页的字", "", "", "第5页的字"])
        self.assertEqual(hashlib.sha256(source.getvalue()).hexdigest(), before)
        copy.close()

    def test_a_page_that_has_words_already_stays_as_it_is(self):
        words = b"BT /F 12 Tf 20 150 Td (%s) Tj ET" % (b"These words can be selected already, more than fifty of them stand here.")
        for body, read, box in ((words, "These words can be se1ected already, more than fifty of thern stand here", [.066, .19, .95, .27]),
                                (b"BT 3 Tr /F 12 Tf 20 150 Td (A scanner program has hidden its own words here) Tj ET", "A scanner program has hidden its own w0rds here", [.066, .19, .92, .27]),
                                (b"BT /F 12 Tf 20 150 Td (42) Tj ET", "42", [.066, .19, .12, .26])):
            row = {**page_of((833, 556))[0], "lines": [{"text": read, "box": box}]}
            with self.subTest(body), self.assertRaisesRegex(CopyProblem, "已经可以搜索"):
                make(small_pdf(body), [row], self.out)
            self.assertFalse(self.out.exists())

    def test_a_header_of_its_own_does_not_make_a_page_searchable(self):
        """电子签名的服务在每页扫描件上写一行真的字；有的 PDF 里的字拿出来是乱码。"""
        header, body = "DocuSign Envelope ID: 0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9", "甲方应当在收到发票之后的三十个工作日内付清全部货款，逾期按日加收万分之五。"
        for own in (header.encode(), b"~~~~ #### ~~~~ #### ~~~~ #### ~~~~ #### ~~~~ #### ~~~~ #### ~~~~ ####"):
            source = small_pdf(b"BT /F 5 Tf 20 190 Td (%s) Tj ET" % own)
            row = page_of((833, 556), texts=(body, body))[0]
            row["lines"].insert(0, {"text": header if own == header.encode() else "扫描件", "box": [.066, .01, .6, .055]})
            made, copy = self.copy(source, [row])
            self.assertEqual((made["added"], made["had"]), ([1], []))
            text = copy[0].get_textpage().get_text_range()
            self.assertEqual((text.count(own.decode()), text.count(body)), (1, 2), text)
            copy.close()

    def test_the_same_words_elsewhere_on_the_page_do_not_count(self):
        """只看这一行自己的位置：别处有同样的字，或者碰巧凑得出这些字，都不算已经搜得到。"""
        foot = lambda words: b"BT /F 9 Tf 20 8 Td (%s) Tj ET" % words  # noqa: E731
        for own, texts in ((b"Agreement No. HT-2024-0017", ("Agreement", "HT-2024-0017")), (b"Signed by the parties on this day, DocuSign Envelope ID: 0A1B2C3D-4E5F-6071", ("Signed by: Martin Beck", "Place: Bonn")),
                           (b"2024: 1,250.00 3,480.50 9,911.75 6,020.10", ("1,205.00 4,380.50", "9,119.57 6,200.01"))):
            with self.subTest(own):
                row, _quads = page_of((833, 556), texts=texts)
                made, copy = self.copy(small_pdf(foot(own)), [row])   # 核对时每一行都要在自己的位置上找到
                self.assertEqual((made["added"], made["had"]), ([1], []))
                self.assertEqual(copy[0].get_textpage().get_text_range().split("\r\n")[1:], list(texts))
                copy.close()

    def test_missing_lines_on_a_tilted_page_are_added_too(self):
        """旧的那一层缺了几行。歪着的页面上，隔壁几行的字不能算在它头上。"""
        words = ["the delivery was checked and signed on the third day", "please return one copy of this sheet to the office", "all prices are stated without tax and in euro here", "the goods remain the property of the seller until paid",
                 "complaints must be made in writing within ten days", "the place of performance is the seat of the company", "partial deliveries are allowed if they are reasonable", "changes to this order need the consent of both sides"]
        size = (1654, 2339)
        for turned in (0, 90):
            for tilt in (0.0, 2.0, 6.0):
                with self.subTest(turned=turned, tilt=tilt):
                    page = size[::-1] if turned else size
                    row, _quads = page_of(page, turned, tilt, texts=words[:1])
                    lines = []
                    for i, text in enumerate(words):
                        upright = size
                        quad = back([[200, 300 + 62 * i], [1400, 300 + 62 * i], [1400, 340 + 62 * i], [200, 340 + 62 * i]], tilt, turned, upright, page)
                        lines.append({"text": text, "box": around(quad, page)})
                    scan = io.BytesIO()
                    picture(page).save(scan, "PDF", resolution=200)
                    _made, old = self.copy(scan, [{**row, "lines": [line for i, line in enumerate(lines) if i not in (2, 5, 6)]}])
                    old.close()
                    before = io.BytesIO(self.out.read_bytes())
                    self.out.unlink()
                    _made, copy = self.copy(before, [{**row, "lines": lines}])
                    text = copy[0].get_textpage().get_text_range()
                    self.assertEqual([text.count(one) for one in words], [1] * 8, text)
                    copy.close()

    def test_only_the_lines_that_are_missing_are_added(self):
        body = b"BT 3 Tr /F 10 Tf 20 150 Td (The first line was hidden here by a scanner) Tj ET"
        row = page_of((833, 556), texts=("下面这一行扫描软件没有认出来",))[0]
        row["lines"].insert(0, {"text": "The first line was hidden here by a scanner", "box": [.066, .2, .72, .27]})
        made, copy = self.copy(small_pdf(body), [row])
        text = copy[0].get_textpage().get_text_range()
        self.assertEqual((made["added"], text.count("first line"), text.count("扫描软件没有认出来")), ([1], 1, 1), text)
        copy.close()

    def test_what_the_page_left_behind_does_not_move_the_words(self):
        size, texts = (833, 556), ("甲方：上海某某贸易有限公司", "Total 1,250.00 EUR end")
        for left in (b"1 Tc", b"3 Tw", b"60 Tz", b"4 Ts", b"1 Tc 3 Tw 200 Tz -6 Ts"):
            with self.subTest(left):
                row, quads = page_of(size, texts=texts)
                _made, copy = self.copy(small_pdf(b"BT /F 9 Tf %s 20 190 Td (Fax page 3 of 7) Tj ET" % left), [row])
                self.right_place(copy[0], size, quads, texts)
                copy.close()

    def test_letters_and_figures_take_half_the_room_of_a_character(self):
        """不然一行里混着写的时候，选中的字和看到的字对不上。"""
        row = page_of((1654, 2339), texts=("甲乙丙丁abcd1234",))[0]
        _made, copy = self.copy(self.scan(), [row])
        at = [x for _ch, (x, _y) in seen(copy[0], (1654, 2339))]
        self.assertAlmostEqual((at[1] - at[0]) / (at[6] - at[5]), 2, delta=.05)
        self.assertAlmostEqual((at[2] - at[1]) / (at[10] - at[9]), 2, delta=.05)
        copy.close()

    def test_copies_that_are_right_are_not_refused(self):
        page, MORE = b"BT /F 9 Tf 20 190 Td (Page 12 of 40) Tj ET", "这一页上认出来的别的字还有很多"
        for body, texts in ((b"", ("𣲗河路12号", "二")), (b"", ("No-", "A-", "第-")), (b"", ("-", "—", "二")), (page, ("12", "二", MORE)), (page, ("Page", "12", MORE + "12")), (b"", ("合计", "合计", "合计"))):
            with self.subTest(texts):
                _made, copy = self.copy(small_pdf(body), [page_of((833, 556), texts=texts)[0]])
                copy.close()

    def test_words_that_run_away_or_are_missing_are_seen(self):
        source, size = self.scan(), (1654, 2339)
        row = page_of(size, texts=("第一行有好几个字", "第二行也有好几个字"))[0]
        made = make(source, [row], self.out)
        check(source, self.out, [row], made)
        for wrong in ({"text": "第一行有好几个字", "box": [.2, .3, .95, .33]}, {"text": "第一行有好几个字和别的", "box": row["lines"][0]["box"]}, {"text": "第一行有好几个字", "box": [.2, .5, .7, .53]}):
            with self.subTest(wrong), self.assertRaisesRegex(CopyProblem, "没有落在该在的地方"):
                check(source, self.out, [{**row, "lines": [wrong, row["lines"][1]]}], made)

    def test_a_column_that_runs_downwards(self):
        size = (1654, 2339)
        row, _quads = page_of(size)
        row["lines"] += [{"text": "竖排的文字从上往下读", "box": [.9, .2, .92, .6]}]
        _made, copy = self.copy(self.scan(), [row])
        chars = [at for ch, at in seen(copy[0], size)][-10:]
        self.assertEqual("".join(ch for ch, _at in seen(copy[0], size))[-10:], "竖排的文字从上往下读")
        self.assertTrue(all(.9 * 1654 < x < .92 * 1654 for x, _y in chars), chars)
        self.assertEqual([y for _x, y in chars], sorted(y for _x, y in chars))
        self.assertLess(chars[0][1], .25 * 2339)
        self.assertGreater(chars[-1][1], .55 * 2339)
        copy.close()

    def test_a_page_that_is_listed_twice_gets_its_words_once(self):
        source = io.BytesIO(small_pdf(b"1 0 0 rg 60 60 40 30 re f").getvalue().replace(b"/Kids[3 0 R]/Count 1", b"/Kids[3 0 R 3 0 R]/Count 2"))
        _made, copy = self.copy(source, [page_of((833, 556), number=n, texts=("同一页",))[0] for n in (1, 2)])
        self.assertEqual([p.get_textpage().get_text_range() for p in copy], ["同一页", "同一页"])
        copy.close()

    def test_a_file_with_a_broken_page_gets_no_copy_and_the_page_is_named(self):
        source = self.scan(count=2)
        good, bad = page_of((1654, 2339))[0], {"page": 2, "lines": [], "problem": "这一页坏了，画不出来。"}
        with self.assertRaisesRegex(CopyProblem, "^第 2 页坏了"):
            make(source, [good, bad], self.out)
        source = io.BytesIO(small_pdf(b"1 0 0 rg 60 60 40 30 re f").getvalue().replace(b"/Kids[3 0 R]/Count 1", b"/Kids[3 0 R 9 0 R]/Count 2"))
        with self.assertRaisesRegex(CopyProblem, "^第 2 页坏了"):   # 没有要求读的那一页
            make(source, [page_of((833, 556))[0]], self.out)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_every_page_carries_only_its_own_letters(self):
        source = self.scan(count=3)
        rows = [page_of((1654, 2339), number=n, texts=("".join(chr(0x4E00 + 400 * n + i) for i in range(60)), "abc"))[0] for n in (1, 2, 3)]
        _made, copy = self.copy(source, rows)
        copy.close()
        self.assertLess(self.out.stat().st_size - len(source.getvalue()), 3 * 6000)

    def test_a_full_disk_is_called_a_full_disk(self):
        class Full(io.BytesIO):
            def write(self, _data):
                raise OSError(28, "No space left on device")
        real = open
        with patch("builtins.open", side_effect=lambda path, *more, **named: Full() if path == self.out else real(path, *more, **named)), self.assertRaises(OSError) as seen_:
            make(self.scan(), [page_of((1654, 2339))[0]], self.out)
        self.assertEqual(seen_.exception.errno, 28)

    def test_what_is_protected_is_not_changed(self):
        source = small_pdf(b"", trailer=b"/Encrypt<</Filter/Standard/V 1/R 2/P -44/O(%s)/U(%s)>>/ID[(0123456789abcdef)(0123456789abcdef)]" % (b"o" * 32, b"u" * 32))
        with patch.object(raw, "FPDF_GetSecurityHandlerRevision", lambda _doc: 2), self.assertRaisesRegex(CopyProblem, "权限保护"):
            make(self.scan(), [page_of((1654, 2339))[0]], self.out)
        del source

    def test_a_copy_that_looks_different_or_has_lost_its_words_is_refused(self):
        source, (row, _quads) = self.scan(count=2), page_of((1654, 2339))
        made = make(source, [row], self.out)
        other = io.BytesIO()
        wrong = [picture((1240, 1754)), picture((1240, 1754))]
        ImageDraw.Draw(wrong[1]).ellipse([300, 300, 340, 340], fill="black")
        wrong[0].save(other, "PDF", save_all=True, append_images=wrong[1:], resolution=150)
        with self.assertRaisesRegex(CopyProblem, "第 2 页和原件看上去不一样"):
            check(other, self.out, [row], made)
        elsewhere = {**row, "lines": [{**line, "box": [v + (.2 if i % 2 else 0) for i, v in enumerate(line["box"])]} for line in row["lines"]]}
        with self.assertRaisesRegex(CopyProblem, "没有落在该在的地方"):
            check(source, self.out, [elsewhere], made)
        self.out.write_bytes(b"%PDF-1.7 broken")
        with self.assertRaisesRegex(CopyProblem, "打不开"):
            check(source, self.out, [row], made)

    def test_a_signed_original_is_mentioned(self):
        source = small_pdf(b"1 0 0 rg 60 60 40 30 re f", b"<</FT/Sig/T(S)/Type/Annot/Subtype/Widget/Rect[0 0 0 0]/P 3 0 R/V 7 0 R>>",
                           b"<</Type/Sig/Filter/Adobe.PPKLite/SubFilter/adbe.pkcs7.detached/ByteRange[0 1 2 3]/Contents<00>>>", page=b"/Annots[6 0 R]", root=b"/AcroForm<</Fields[6 0 R]/SigFlags 3>>")
        made, copy = self.copy(source, [page_of((833, 556))[0]])
        self.assertTrue(made["signed"])
        copy.close()

    def test_links_bookmarks_and_form_fields_survive(self):
        source = small_pdf(b"1 0 0 rg 60 60 40 30 re f", b"<</Type/Annot/Subtype/Link/Rect[10 10 50 50]/Border[0 0 0]/A<</S/URI/URI(https://example.com/)>>>>",
                           b"<</Type/Outlines/First 8 0 R/Last 8 0 R/Count 1>>", b"<</Title(Kapitel)/Parent 7 0 R/Dest[3 0 R/Fit]>>", page=b"/Annots[6 0 R]", root=b"/Outlines 7 0 R")
        _made, copy = self.copy(source, [page_of((833, 556))[0]])
        self.assertEqual(raw.FPDFPage_GetAnnotCount(copy[0]), 1)
        self.assertEqual([b.get_title() for b in copy.get_toc()], ["Kapitel"])
        copy.close()


class TestPictures(Area):
    def test_every_kind_of_picture_becomes_a_page_that_looks_like_it(self):
        size = (900, 1300)
        for kind, mode, more in (("PNG", "RGB", {}), ("PNG", "L", {}), ("PNG", "1", {}), ("PNG", "P", {}), ("JPEG", "RGB", {"quality": 95}), ("JPEG", "L", {}), ("JPEG", "CMYK", {}), ("TIFF", "1", {"compression": "group4"}),
                                 ("BMP", "RGB", {}), ("WEBP", "RGB", {"lossless": True})):
            with self.subTest(kind=kind, mode=mode):
                source = io.BytesIO()
                picture(size, mode).save(source, kind, **more)
                book = open_pages(source)
                looks = np.asarray(book.page(1).convert("RGB")).astype(int)
                book.close()
                row, quads = page_of(size)
                made, copy = self.copy(source, [row])
                self.assertEqual(made, {"pages": 1, "added": [1], "had": [], "signed": False})
                self.right_place(copy[0], size, quads)
                shown = np.asarray(copy[0].render(scale=size[0] / copy[0].get_size()[0]).to_pil().convert("RGB").resize(size)).astype(int)
                self.assertLess(np.abs(shown - looks).mean(), 1.5)
                copy.close()

    def test_a_heic_photo_becomes_a_page(self):
        source = io.BytesIO(heic.turned(heic.SMALL, b"irot", 1))
        try:
            looks = open_pages(source).page(1)
        except FileProblem as exc:
            self.skipTest(str(exc))
        self.assertEqual(looks.size, (64, 96))
        made, copy = self.copy(source, [page_of(looks.size)[0]])
        self.assertEqual(made, {"pages": 1, "added": [1], "had": [], "signed": False})
        shown = copy[0].render(scale=64 / copy[0].get_size()[0]).to_pil().convert("RGB").resize(looks.size)
        self.assertLess(np.abs(np.asarray(shown).astype(int) - np.asarray(looks).astype(int)).mean(), 6)
        copy.close()

    def test_a_phone_photo_is_shown_upright(self):
        for orientation in (1, 3, 6, 8, 2, 5):
            with self.subTest(orientation=orientation):
                image, source = picture((800, 600)), io.BytesIO()
                exif = Image.Exif()
                exif[0x112] = orientation
                image.save(source, "JPEG", exif=exif, quality=95)
                book = open_pages(source)
                looks = book.page(1)
                book.close()
                row, quads = page_of(looks.size)
                _made, copy = self.copy(source, [row])
                w, h = copy[0].get_size()
                self.assertAlmostEqual(w / h, looks.width / looks.height, delta=.01)
                shown = np.asarray(copy[0].render(scale=looks.width / w).to_pil().convert("RGB").resize(looks.size)).astype(int)
                self.assertLess(np.abs(shown - np.asarray(looks).astype(int)).mean(), 3)
                self.right_place(copy[0], looks.size, quads)
                copy.close()

    def test_the_picture_of_a_photo_is_kept_and_what_is_hidden_in_it_is_not(self):
        source, exif = io.BytesIO(), Image.Exif()
        exif[0x112], exif[0x110] = 6, "Secret Phone 7"
        exif.get_ifd(0x8825)[1] = "N"
        picture((1200, 900)).save(source, "JPEG", exif=exif, quality=90, comment=b"at home", icc_profile=b"profile" * 20)
        data = source.getvalue()
        source.write(b"\0\0\0\x18ftypmp42 a short film with GPS" + data)   # 会动的照片：录像和另一张照片接在后面
        _made, copy = self.copy(source, [page_of((900, 1200))[0]])
        copy.close()
        made = self.out.read_bytes()
        self.assertEqual(made.count(data[data.index(b"\xff\xda"):]), 1, "not a byte of the picture is changed")
        self.assertLess(len(made), len(data) + 8000)
        for hidden in (b"Secret Phone", b"at home", b"Exif", b"profile", b"ftypmp42"):
            self.assertIn(hidden, source.getvalue())
            self.assertNotIn(hidden, made)

    def test_every_kind_of_photo_keeps_its_picture(self):
        """渐进的照片有好几段画面，中间夹着别的；存成红绿蓝的要留下那句说明，不然颜色全变。"""
        image, small = picture((400, 300)), picture((60, 40))
        for name, more in (("plain", {}), ("progressive", {"progressive": True}), ("rgb", {"keep_rgb": True}), ("restart", {"restart_marker_blocks": 7}), ("grey", {})):
            with self.subTest(name):
                out = io.BytesIO()
                (image.convert("L") if name == "grey" else image).save(out, "JPEG", quality=92, **more)
                data = out.getvalue()
                if data[2:4] == b"\xff\xe0":   # 开头那一段里也能藏一张小图
                    data = data[:4] + struct.pack(">H", 16 + 3 * 2400) + data[6:18] + bytes([60, 40]) + small.tobytes() + data[20:]
                clean = bare(data + b"\xff\xd8 more \xff\xd9")
                self.assertEqual(b"Adobe" in clean, name == "rgb", "without this note, programs take red, green and blue for something else")
                self.assertTrue(clean.endswith(b"\xff\xd9") and b"more" not in clean and small.tobytes()[:900] not in clean)
                with Image.open(io.BytesIO(data)) as one, Image.open(io.BytesIO(clean)) as two:
                    self.assertEqual(one.convert("RGB").tobytes(), two.convert("RGB").tobytes())
        for broken in (data[:len(data) // 2], b"\xff\xd8\xff", b"\xff\xd8 no"):
            with self.assertRaises((ValueError, IndexError, struct.error)):
                bare(broken)

    def test_large_pictures_keep_every_point_and_their_size_on_paper(self):
        with patch.object(pages, "LARGEST", 200_000):   # 认字时缩小，做副本时不缩
            for kind, mode, more in (("JPEG", "RGB", {"quality": 90}), ("TIFF", "1", {"compression": "group4"}), ("PNG", "L", {})):
                with self.subTest(kind):
                    source = io.BytesIO()
                    picture((827, 1169), mode).save(source, kind, dpi=(100, 100), **more)
                    small = open_pages(source).page(1).size
                    self.assertLess(small[0], 827)
                    row, quads = page_of(small)
                    _made, copy = self.copy(source, [row])
                    self.assertEqual([round(v) for v in copy[0].get_size()], [595, 842], "an A4 sheet")
                    self.right_place(copy[0], small, quads)
                    copy.close()
                    self.assertIn(b"/Width 827/Height 1169", self.out.read_bytes())
                    self.assertEqual(b"/BitsPerComponent 1/" in self.out.read_bytes(), mode == "1", "black and white stays black and white")
            with patch.object(searchable, "FULL", 200_000):
                source = io.BytesIO()
                picture((827, 1169), "L").save(source, "PNG", dpi=(100, 100))
                _made, copy = self.copy(source, [page_of((827, 1169))[0]])
                self.assertEqual([round(v) for v in copy[0].get_size()], [595, 842], "smaller, but still an A4 sheet")
                copy.close()

    def test_the_size_on_paper(self):
        for dpi, size, paper in (((204, 98), (1728, 1100), (610, 808)), ((300, 300), (2480, 1000), (595, 240)), (None, (1000, 2000), (421, 842)), ((72, 72), (1000, 2000), (421, 842)), ((1, 1), (1000, 2000), (421, 842))):
            with self.subTest(dpi):
                source = io.BytesIO()
                picture(size, "L").save(source, "TIFF", **({"dpi": dpi} if dpi else {}))
                row, quads = page_of(size)
                _made, copy = self.copy(source, [row])
                self.assertEqual([round(v) for v in copy[0].get_size()], list(paper))
                self.right_place(copy[0], size, quads)
                copy.close()

    def test_grey_with_sixteen_bits_is_not_stretched(self):
        source = io.BytesIO()
        Image.fromarray(np.linspace(20000, 40000, 900 * 600).reshape(900, 600).astype(np.uint16)).save(source, "PNG")
        _made, copy = self.copy(source, [page_of((600, 900))[0]])
        shown = np.asarray(copy[0].render(scale=1).to_pil().convert("L"))
        self.assertTrue(70 < shown.min() < 85 and 150 < shown.max() < 162, (shown.min(), shown.max()))
        copy.close()

    def test_small_and_difficult_pictures_are_not_refused(self):
        checker = Image.fromarray(((np.indices((600, 400)).sum(0) % 2) * 255).astype(np.uint8))
        noise = Image.fromarray(np.random.default_rng(1).integers(0, 256, (700, 500), dtype=np.uint8))
        words = picture((900, 1300))
        for name, image in (("checker", checker), ("noise", noise), ("dark", Image.eval(words, lambda v: 255 - v)), *((str(size), words.crop((80, 120, 80 + size[0], 120 + size[1]))) for size in ((60, 20), (80, 24), (100, 30), (150, 40), (164, 184), (300, 900)))):
            for kind in ("PNG", "JPEG"):
                with self.subTest(name=name, kind=kind):
                    source = io.BytesIO()
                    image.save(source, kind)
                    row = page_of(image.size, texts=("字",))[0]
                    _made, copy = self.copy(source, [row])
                    copy.close()

    def test_a_page_with_another_picture_is_refused(self):
        source, other = io.BytesIO(), io.BytesIO()
        image = picture((900, 1300))
        image.save(source, "PNG")
        row = page_of((900, 1300))[0]
        made = make(source, [row], self.out)
        painted = image.copy()
        ImageDraw.Draw(painted).rectangle([80, 840, 760, 870], fill="white")   # 只少了一条线的一段
        for wrong in (image.rotate(180), image.convert("L").point(lambda v: 255 - v), Image.new("RGB", image.size, "white"), painted):
            other.seek(0)
            wrong.save(other, "PNG")
            with self.assertRaisesRegex(CopyProblem, "看上去不一样"):
                check(other, self.out, [row], made)

    def test_the_pages_of_a_tiff_and_the_size_on_paper(self):
        source = io.BytesIO()
        sheets = [picture((1654, 2339), "L") for _ in range(3)]
        sheets[0].save(source, "TIFF", save_all=True, append_images=sheets[1:], compression="tiff_deflate", dpi=(200, 200))
        made, copy = self.copy(source, [page_of((1654, 2339), number=n)[0] for n in (1, 3)])
        self.assertEqual((made["pages"], made["added"]), (3, [1, 3]))
        self.assertEqual([round(v) for v in copy[0].get_size()], [595, 842], "an A4 sheet")
        copy.close()

    def test_a_picture_without_words_and_what_cannot_be_printed(self):
        source = io.BytesIO()
        picture((400, 300)).save(source, "PNG")
        with self.assertRaises(CopyProblem):
            make(source, [{**page_of((400, 300))[0], "lines": []}], self.out)
        self.assertFalse(self.out.exists())
        row = page_of((400, 300), texts=("好\x00的\u200b字", "\x07"))[0]
        _made, copy = self.copy(source, [row])
        self.assertEqual(copy[0].get_textpage().get_text_range().split(), ["好的字"])
        copy.close()


class TestFont(unittest.TestCase):
    def test_the_font_without_strokes_is_a_proper_file(self):
        data = blank_font()
        count = struct.unpack(">H", data[4:6])[0]
        names = set()
        for i in range(count):
            name, total, at, length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
            names.add(name)
            part = data[at:at + length] + b"\0" * (-length % 4)
            self.assertLessEqual(at + length, len(data))
            if name != b"head":
                self.assertEqual(sum(struct.unpack(">%dI" % (len(part) // 4), part)) & 0xFFFFFFFF, total, name)
        self.assertEqual(names, {b"glyf", b"head", b"hhea", b"hmtx", b"loca", b"maxp"})
        self.assertEqual(sum(struct.unpack(">%dI" % (len(data) // 4), data)) & 0xFFFFFFFF, 0xB1B0AFBA)

    def test_many_different_letters(self):
        area = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        text = "".join(chr(n) for n in range(0x4E00, 0x4E00 + 900))
        source, out = io.BytesIO(), Path(area.name) / "a.pdf"
        picture((900, 1300)).save(source, "PNG")
        row = page_of((900, 1300), texts=[text[i:i + 60] for i in range(0, 120, 60)])[0]
        row["lines"] = [{"text": text[i:i + 60], "box": [.1, .05 + i / 1200, .9, .06 + i / 1200]} for i in range(0, 900, 60)]
        check(source, out, [row], make(source, [row], out))
        copy = pdfium.PdfDocument(out)
        self.assertEqual("".join(copy[0].get_textpage().get_text_range().split()), text)
        copy.close()
        self.assertIn(b"/ToUnicode", out.read_bytes())
        self.assertTrue(any(b"beginbfchar" in zlib.decompress(p.split(b"stream\n", 1)[1].split(b"\nendstream")[0]) for p in out.read_bytes().split(b" 0 obj\n") if b"/FlateDecode/Length" in p))


if __name__ == "__main__":
    unittest.main()
