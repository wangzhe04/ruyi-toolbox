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

from ruyi_scan_text.lines import around
from ruyi_scan_text.pages import FileProblem, open_pages
from . import heic
from ruyi_scan_text.searchable import CopyProblem, bare, blank_font, check, make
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
        pages = [picture(size) for _ in range(count)]
        pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150, **more)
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
        for body in (words, b"BT 3 Tr /F 12 Tf 20 150 Td (A scanner program has hidden its own words here, about seventy.) Tj ET"):
            with self.subTest(body), self.assertRaisesRegex(CopyProblem, "已经可以搜索"):
                make(small_pdf(body), [page_of((833, 556))[0]], self.out)
            self.assertFalse(self.out.exists())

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
        _made, copy = self.copy(source, [page_of((900, 1200))[0]])
        copy.close()
        made = self.out.read_bytes()
        self.assertIn(data[data.index(b"\xff\xda"):], made, "not a byte of the picture is changed")
        self.assertLess(len(made), len(data) + 8000)
        self.assertIn(b"profile" * 20, made, "the colours stay the same")
        for hidden in (b"Secret Phone", b"at home", b"Exif"):
            self.assertIn(hidden, data)
            self.assertNotIn(hidden, made)
        Image.open(io.BytesIO(bare(data))).load()

    def test_the_pages_of_a_tiff_and_the_size_on_paper(self):
        source = io.BytesIO()
        pages = [picture((1654, 2339), "L") for _ in range(3)]
        pages[0].save(source, "TIFF", save_all=True, append_images=pages[1:], compression="tiff_deflate", dpi=(200, 200))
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
