"""各种文件怎样变成一页页图像，打不开的怎样说。"""
import hashlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image, ImageDraw

from ruyi_scan_text import pages, photo
from ruyi_scan_text.pages import FileProblem, check_file, check_path, chosen, open_pages
from .heic import SMALL, turned

COLOURS = {"R": (255, 0, 0), "B": (0, 0, 255), "W": (255, 255, 255)}

try:
    import pypdfium2
except ImportError:
    pypdfium2 = None


def saved(image, kind, **more):
    out = io.BytesIO()
    image.save(out, kind, **more)
    return out


def pdf(body: bytes, *extra: bytes, size=(300, 200), rotate=0, trailer: bytes = b"", root: bytes = b"", page: bytes = b"") -> io.BytesIO:
    """最小的一页 PDF。"""
    parts = [b"<</Type/Catalog/Pages 2 0 R%s>>" % root, b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]/Rotate %d/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>%s>>" % (*size, rotate, page),
             b"<</Length %d>>stream\n%s\nendstream" % (len(body), body), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", *extra]
    out, at = b"%PDF-1.4\n", []
    for i, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, p)
    where = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(parts) + 1) + b"".join(b"%010d 00000 n \n" % n for n in at)
    return io.BytesIO(out + b"trailer<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF" % (len(parts) + 1, trailer, where))


def rc4(key: bytes, data: bytes) -> bytes:
    box, j = list(range(256)), 0
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) % 256
        box[i], box[j] = box[j], box[i]
    out, i, j = bytearray(), 0, 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + box[i]) % 256
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) % 256])
    return bytes(out)


def locked_pdf(password=b"geheim") -> io.BytesIO:
    """要密码才能打开的 PDF（标准加密，第 2 版），照规范现做一份。"""
    pad = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
    user, name = (password + pad)[:32], b"0123456789abcdef"
    owner = rc4(hashlib.md5(user).digest()[:5], user)
    key = hashlib.md5(user + owner + (-4 & 0xFFFFFFFF).to_bytes(4, "little") + name).digest()[:5]
    guard = b"<</Filter/Standard/V 1/R 2/O<%s>/U<%s>/P -4>>" % (owner.hex().encode(), rc4(key, pad).hex().encode())
    return pdf(b"", guard, trailer=b"/Encrypt 6 0 R/ID[<%s><%s>]" % (name.hex().encode(), name.hex().encode()))


class Problem(unittest.TestCase):
    def code(self, code, do):
        with self.assertRaises(FileProblem) as caught:
            do()
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)


class Choosing(Problem):
    def test_ways_to_write_it(self):
        for text, want in (("", [1, 2, 3, 4, 5]), (None, [1, 2, 3, 4, 5]), ("2", [2]), ("4-5,1", [1, 4, 5]), (" 1 - 2 ，5", [1, 2, 5]), ("3,3,2-3", [2, 3])):
            self.assertEqual(chosen(text, 5), want, text)

    def test_a_page_that_is_not_there_is_not_passed_over(self):
        self.assertIn("只有 5 页", self.code("pages", lambda: chosen("4-9", 5)))
        for text in ("0", "3-2", "a", "1-", "1;2", "-3"):
            self.code("pages", lambda text=text: chosen(text, 5))

    def test_too_many_at_once(self):
        self.assertIn("1-300", self.code("too_many", lambda: chosen("", 301)))
        self.assertEqual(len(chosen("2-301", 301)), 300)
        self.code("pages", lambda: chosen("1-999999", 5))


class Files(Problem):
    def test_where_and_what(self):
        with tempfile.TemporaryDirectory(prefix="扫描 ") as folder:
            place = Path(folder) / "页 一.png"
            self.code("path", lambda: check_path("a.pdf"))
            self.code("path", lambda: check_path("\\\\server\\a.pdf"))
            self.code("path", lambda: check_path(None))
            self.code("not_found", lambda: check_file(str(place)))
            place.write_bytes(b"")
            self.code("empty", lambda: check_file(str(place)))
            place.write_bytes(b"hello, this is text")
            self.code("format", lambda: check_file(str(place)))
            for kind in ("PNG", "JPEG", "BMP", "TIFF", "WEBP", "GIF"):
                place.write_bytes(saved(Image.new("RGB", (40, 30), "white"), kind).getvalue())
                self.assertEqual(check_file(str(place)), place, kind)
                self.assertEqual(open_pages(io.BytesIO(place.read_bytes())).page(1).size, (40, 30), kind)


class Photos(Problem):
    """手机的 HEIC 照片，由 Windows 打开。"""

    def setUp(self):
        try:
            photo.picture(SMALL, 1, 10 ** 6)
        except photo.PhotoError as exc:
            self.skipTest("this computer cannot open HEIC: %s" % exc)

    def corners(self, data):
        page = open_pages(io.BytesIO(data)).page(1)
        w, h = page.size
        near = lambda at: next((n for n, c in COLOURS.items() if all(abs(a - b) < 40 for a, b in zip(page.getpixel(at), c))), page.getpixel(at))  # noqa: E731
        return page.size, "".join(near(at) for at in ((w // 4, h // 4), (3 * w // 4, h // 4), (w // 4, 3 * h // 4), (3 * w // 4, 3 * h // 4)))

    def test_it_is_opened_the_right_way_up(self):
        book = open_pages(io.BytesIO(SMALL))
        self.assertEqual((book.count, book.has_text(1)), (1, False))
        for kind, value, size, seen in ((None, 0, (96, 64), "RWWB"), (b"irot", 1, (64, 96), "WBRW"), (b"irot", 2, (96, 64), "BWWR"), (b"irot", 3, (64, 96), "WRBW"), (b"imir", 1, (96, 64), "WRBW")):
            self.assertEqual(self.corners(turned(SMALL, kind, value) if kind else SMALL), (size, seen), (kind, value))

    def test_a_large_one_is_made_smaller(self):
        with patch.object(pages, "LARGEST", 96 * 64 // 4):
            self.assertEqual(self.corners(SMALL), ((48, 32), "RWWB"))
        with patch.object(pages, "MAX_PIXELS", 100):
            self.code("too_large", lambda: open_pages(io.BytesIO(SMALL)))
        with patch.object(photo, "LARGEST_FILE", len(SMALL) - 1):
            self.code("too_large", lambda: open_pages(io.BytesIO(SMALL)))

    def test_nothing_is_kept(self):
        held = []
        with patch.object(photo, "_release", side_effect=lambda thing, real=photo._release: held.append(thing.value) or real(thing)):
            photo.picture(SMALL, 1, 1000)
        self.assertEqual(len(held), 6)   # 工厂、文件、解码器、照片、缩小、转彩色


class Unreadable(Problem):
    def test_it_says_what_may_be_missing(self):
        nothing = SMALL.replace(struct.pack(">II", 96, 64), bytes(8))   # 说自己是 0×0 的
        self.assertNotEqual(nothing, SMALL)
        for data in (b"\0\0\0\x18ftypheic" + bytes(20), SMALL[:200], nothing):
            said = self.code("format", lambda d=data: open_pages(io.BytesIO(d)).page(1))
            for word in ("HEIC", "HEIF 图像扩展", "HEVC 视频扩展", "JPG"):
                self.assertIn(word, said)


class Pictures(Problem):
    def test_a_photo_taken_sideways(self):
        image = Image.new("RGB", (60, 40), "white")
        image.putpixel((0, 0), (0, 0, 0))
        exif = Image.Exif()
        exif[0x0112] = 6   # 要顺时针转 90 度才正
        self.assertEqual(open_pages(saved(image, "PNG", exif=exif)).page(1).size, (40, 60))

    def test_transparent_parts_are_paper(self):
        self.assertEqual(open_pages(saved(Image.new("RGBA", (10, 10), (0, 0, 0, 0)), "PNG")).page(1).getpixel((5, 5)), (255, 255, 255))

    def test_sixteen_bits_do_not_turn_white(self):
        deep = Image.fromarray(np.array([[1000, 60000]] * 2, np.uint16))
        page = open_pages(saved(deep, "PNG")).page(1)
        self.assertEqual((page.getpixel((0, 0))[0], page.getpixel((1, 0))[0]), (0, 255))

    def test_all_pages_of_a_tiff(self):
        sheets = [Image.new("L", (30 + 10 * i, 20), 255) for i in range(3)]
        book = open_pages(saved(sheets[0], "TIFF", save_all=True, append_images=sheets[1:]))
        self.assertEqual((book.count, [book.page(n).width for n in (3, 1, 2)]), (3, [50, 30, 40]))

    def test_the_file_stays_open_for_the_one_who_opened_it(self):
        sheet = Image.new("RGB", (300, 200), "white")
        for kind in ("PNG", "TIFF", "JPEG", *(["PDF"] if pypdfium2 else [])):
            source = saved(sheet, kind)
            book = open_pages(source)
            book.page(1)
            book.close()
            self.assertFalse(source.closed, kind)
            source.seek(0)

    def test_large_pictures_are_made_smaller_and_giant_ones_refused(self):
        for mode, size in (("RGB", (6000, 4000)), ("1", (12000, 9000)), ("L", (9000, 9000))):
            exif = Image.Exif()
            exif[0x0112] = 6
            page = open_pages(saved(Image.new(mode, size, "white"), "PNG", exif=exif)).page(1)
            self.assertTrue(pages.LARGEST * .6 < page.width * page.height <= pages.LARGEST * 1.01, (mode, page.size))
            self.assertAlmostEqual(page.height / page.width, size[0] / size[1], delta=.01, msg="turned as the photo says")
        self.assertEqual(open_pages(saved(Image.new("L", (1080, 12000), 255), "PNG")).page(1).size, (1080, 12000))   # 长截图不缩：缩了就看不清
        with patch.object(pages, "MAX_PIXELS", 800):
            self.code("too_large", lambda: open_pages(saved(Image.new("L", (30, 30)), "PNG")))
            tiff = saved(Image.new("L", (20, 20)), "TIFF", save_all=True, append_images=[Image.new("L", (30, 30))])
            self.code("too_large", lambda: open_pages(tiff).page(2))

    def test_cut_off_in_the_middle(self):
        noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (200, 200), np.uint8))
        whole = saved(noise, "PNG").getvalue()
        self.code("damaged", lambda: open_pages(io.BytesIO(whole[:len(whole) // 2])).page(1))
        self.code("damaged", lambda: open_pages(io.BytesIO(whole[:20])))


@unittest.skipUnless(pypdfium2, "needs pypdfium2")
class Pdfs(Problem):
    def test_a_page_is_drawn_at_the_right_size_and_way_up(self):
        for turn, size in ((0, (833, 556)), (90, (556, 833))):
            page = open_pages(pdf(b"0 0 60 40 re f", rotate=turn)).page(1)
            self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(page.size, size)), page.size)
            w, h = page.size
            corner = (20, h - 20) if not turn else (20, 20)
            self.assertEqual(page.getpixel(corner), (0, 0, 0))
            self.assertEqual(page.getpixel((w - 20, 20)), (255, 255, 255))

    def test_a_giant_drawing_does_not_fill_the_memory(self):
        w, h = open_pages(pdf(b"", size=(14000, 9000))).page(1).size
        self.assertLessEqual(w * h, pages.LARGEST * 1.01)

    def test_pages_that_already_have_text(self):
        words = b"BT /F 12 Tf 20 150 Td 14 TL (%s) Tj T* (%s) Tj ET"
        self.assertTrue(open_pages(pdf(words % (b"This page has real words of its own,", b"clearly more than fifty characters."))).has_text(1))
        self.assertFalse(open_pages(pdf(words % (b"Page 1", b""))).has_text(1))
        hidden = words.replace(b"BT ", b"BT 3 Tr ") % (b"A scanner program recognised this itself,", b"nobody sees it and it may be wrong.")
        self.assertFalse(open_pages(pdf(hidden)).has_text(1))

    def test_what_was_typed_into_a_form_is_drawn(self):
        field = (b"<</Type/Annot/Subtype/Widget/FT/Tx/T(sum)/V(98)/Rect[100 80 200 120]/P 3 0 R/F 4/AP<</N 7 0 R>>>>",
                 b"<</Type/XObject/Subtype/Form/BBox[0 0 100 40]/Length 15>>stream\n0 0 100 40 re f\nendstream")
        page = open_pages(pdf(b"", *field, root=b"/AcroForm<</Fields[6 0 R]>>", page=b"/Annots[6 0 R]")).page(1)
        x, y = 150 * 200 // 72, (200 - 100) * 200 // 72
        self.assertLess(sum(page.getpixel((x, y))), 300)

    def test_locked_damaged_and_empty(self):
        self.assertIn("密码", self.code("password", lambda: open_pages(locked_pdf())))
        self.assertEqual(open_pages(locked_pdf(b"")).count, 1)   # 只限制打印的那种，不用密码
        self.code("damaged", lambda: open_pages(io.BytesIO(b"%PDF-1.4\n" + b"garbage " * 200)))

    def test_a_scan_written_by_a_picture_program(self):
        sheet = Image.new("RGB", (400, 300), "white")
        ImageDraw.Draw(sheet).rectangle((50, 50, 100, 80), fill="black")
        book = open_pages(saved(sheet, "PDF", save_all=True, append_images=[sheet, sheet], resolution=200))
        page = book.page(3)
        self.assertEqual((book.count, book.has_text(3)), (3, False))
        self.assertTrue(abs(page.width - 400) <= 1 and page.getpixel((75, 65))[0] < 60)


if __name__ == "__main__":
    unittest.main()
