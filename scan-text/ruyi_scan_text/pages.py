"""一个文件里的页面，一页一页变成图像。PDF、TIFF 和常见的图片。"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys

DPI = 200              # PDF 按这个精度画成图。更细的没有更准，只会更慢
LARGEST = 16_000_000   # 一页最多这么多像素，更大的先缩小。A4 按 300 dpi 是 870 万，A3 是 1740 万
MAX_PAGES = 300        # 一次最多读多少页：每页两三秒，大约十到十五分钟
MAX_FILES = 50         # 一次最多交多少个文件，加起来也不超过 MAX_PAGES 页
MAX_PIXELS = 300_000_000   # 再大的图片不打开：内存放不下
HEIC = (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheim")


BROKEN = (OSError, SyntaxError, ValueError, EOFError, TypeError, LookupError, ArithmeticError, AttributeError)   # 坏文件会让 Pillow 抛出这些里的任何一种，TIFF 最多


class FileProblem(Exception):
    """给用户看的原因。code 给程序看。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def sniff(path) -> str:
    """按文件头认格式，不信扩展名。认不出回空串。"""
    with open(path, "rb") as fh:
        head = fh.read(1024)
    if b"%PDF-" in head:
        return "pdf"
    if head[:8] == b"\x89PNG\r\n\x1a\n" or head[:3] == b"\xff\xd8\xff" or head[:2] == b"BM":
        return "image"
    if head[:4] in (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"):
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP" or head[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if head[4:12] in HEIC:
        return "heic"
    return ""


def check_path(value) -> Path:
    """只看写法，不碰磁盘。"""
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise FileProblem("path", "没有给出文件的位置。")
    path = Path(value.strip().strip('"'))
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise FileProblem("path", "请给出这台电脑上文件的完整路径，例如 D:\\扫描\\合同.pdf。不支持网址和网络共享。")
    return path


def check_file(value) -> Path:
    """提示里不写文件名：做到一半出的错会存进如意的项目记录。"""
    path = check_path(value)
    try:
        if not path.is_file():
            raise FileProblem("not_found", "找不到这个文件。它可能被移动、改名或删除了，请核对位置。")
        if not path.stat().st_size:
            raise FileProblem("empty", "这个文件是空的。")
        kind = sniff(path)
    except OSError as exc:
        raise FileProblem("unreadable", "读不了这个文件（%s）。它可能正被别的程序占用。" % (exc.strerror or exc)) from None
    if not kind:
        raise FileProblem("format", "认不出这个文件的格式。支持 PDF、JPG、PNG、TIFF、BMP、WEBP，和手机的 HEIC 照片。")
    return path


def hold(path):
    """一直开着文件：别人还能改名、移走、删除它，但改不了里面的内容。这样名字后来指着谁都不要紧。"""
    if os.name != "nt":
        return open(path, "rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x80000000, 1 | 4, None, 3, 0, None)   # 读；许别人读和删，不许写
    if handle in (None, wintypes.HANDLE(-1).value):
        raise FileProblem("unreadable", "读文件时出错（代码 %d）。它可能正被别的程序占用。" % ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


def chosen(value, count: int) -> list[int]:
    """"1-3,8" → [1, 2, 3, 8]。不写就是全部。写了没有的页就说清楚，不悄悄略过。"""
    text = re.sub(r"\s", "", value or "").replace("，", ",").replace("、", ",").replace("—", "-").replace("–", "-")
    if not text:
        out = list(range(1, count + 1))
    else:
        out = set()
        for part in text.split(","):
            m = re.fullmatch(r"(\d{1,6})(?:-(\d{1,6}))?", part)
            first, last = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
            if not 1 <= first <= last:
                raise FileProblem("pages", "页码要写成 1-3,8 这样。")
            if last > count:
                raise FileProblem("pages", "这个文件只有 %d 页，没有第 %d 页。" % (count, last))
            out.update(range(first, last + 1))
        out = sorted(out)
    if len(out) > MAX_PAGES:
        raise FileProblem("too_many", "一次最多读 %d 页，这次有 %d 页。请用页码分几次读，例如 1-%d。" % (MAX_PAGES, len(out), MAX_PAGES))
    return out


class Images:
    """图片，或者有好几页的 TIFF。"""

    def __init__(self, source):
        from PIL import Image, UnidentifiedImageError
        Image.MAX_IMAGE_PIXELS = None   # 它只是提醒一声，到两倍才拒绝。这里自己看大小
        try:
            source.seek(0)
            self.image = Image.open(source)
            self.count = getattr(self.image, "n_frames", 1) if self.image.format in ("TIFF", "MPO") else 1
            if self.image.format == "MPO":   # 有些手机照片里还藏着一张小图
                self.count = 1
        except (UnidentifiedImageError, *BROKEN):
            raise FileProblem("damaged", "这个图片文件坏了，打不开。") from None
        self._size()

    def _size(self) -> None:
        if self.image.width * self.image.height > MAX_PIXELS:
            raise FileProblem("too_large", "这张图片太大了，打不开。请先缩小再试。")

    def has_text(self, _number: int) -> bool:
        return False

    def page(self, number: int, largest: int | None = None, plain: bool = False):
        """plain：给人看的样子。不然 16 位灰度会把明暗拉开，好认字。"""
        from PIL import Image, ImageOps
        largest = largest or LARGEST
        try:
            if self.count > 1:
                self.image.seek(number - 1)
                self._size()
            image, large = self.image, self.image.width * self.image.height / largest
            if large >= 4 and image.mode in ("1", "L", "RGB"):   # 先缩小再转成彩色，省得一张大图占满内存
                turned = image.getexif()
                image = (image.convert("L") if image.mode == "1" else image).reduce(int(large ** .5))
                image.getexif().update(turned)
            image = ImageOps.exif_transpose(image)   # 手机横着拍的照片，方向写在附注里
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:   # 透明的地方当成白纸
                image = image.convert("RGBA")
                paper = Image.new("RGBA", image.size, "white")
                paper.alpha_composite(image)
                image = paper
            elif image.mode.startswith("I") or image.mode == "F":   # 16 位灰度：直接转会全白
                low, high = image.getextrema()
                if plain and image.mode != "F" and 0 <= low and high < 65536:
                    low, high = 0, 65535
                image = image.convert("F").point(lambda v, k=255 / max(1, high - low), z=low: (v - z) * k).convert("L")
            image = image.convert("RGB")
        except BROKEN:
            raise FileProblem("damaged", "图片坏了，读不出来。") from None
        large = image.width * image.height / largest
        if large > 1:
            image = image.resize([max(1, round(n / large ** .5)) for n in image.size], Image.BICUBIC)
        return image

    def close(self) -> None:
        self.image = None   # 不叫它自己关：Pillow 会把别人交给它的文件也关掉，而那个文件最后还要核对一次


class Photo:
    """手机的 HEIC 照片。"""

    def __init__(self, source):
        from . import photo
        source.seek(0)
        self.data = source.read(photo.LARGEST_FILE + 1)
        if len(self.data) > photo.LARGEST_FILE:
            raise FileProblem("too_large", "这张图片太大了，打不开。请先缩小再试。")
        sizes = self._ask(photo.sizes)
        if any(w * h > MAX_PIXELS for w, h in sizes):
            raise FileProblem("too_large", "这张图片太大了，打不开。请先缩小再试。")
        self.count = len(sizes)

    def _ask(self, what, *more):
        from . import photo
        try:
            return what(self.data, *more)
        except (photo.PhotoError, OSError) as exc:
            print("a HEIC picture could not be opened: %s" % exc, file=sys.stderr, flush=True)
            raise FileProblem("format", photo.CANNOT) from None

    def has_text(self, _number: int) -> bool:
        return False

    def page(self, number: int, largest: int | None = None):
        from . import photo
        return self._ask(photo.picture, number, largest or LARGEST)

    def close(self) -> None:
        self.data = b""


class Pdf:
    def __init__(self, source):
        import pypdfium2 as pdfium
        self.error = pdfium.PdfiumError
        source.seek(0)
        try:
            self.file = pdfium.PdfDocument(source)
            self.count = len(self.file)
        except pdfium.PdfiumError as exc:
            if "password" in str(exc).lower():
                raise FileProblem("password", "这个 PDF 有打开密码。请先去掉密码，再读一次。") from None
            raise FileProblem("damaged", "这个 PDF 坏了，打不开。") from None
        if not self.count:
            raise FileProblem("empty", "这个 PDF 里没有页面。")
        try:
            self.file.init_forms()   # 不叫这一声，填在表单里的字就画不出来
        except pdfium.PdfiumError:
            pass

    def has_text(self, number: int) -> bool:
        """这一页本来就有文字，不用识别。几个字不算：扫描软件常会盖一行页眉。

        看不见的字也不算：那是扫描软件自己识别过一遍留下的，一样会错。"""
        import ctypes
        import pypdfium2.raw as raw
        try:
            page = self.file[number - 1]
            text, count = page.get_textpage(), 0
            for one in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
                if raw.FPDFTextObj_GetTextRenderMode(one) not in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP):
                    size = raw.FPDFTextObj_GetText(one, text, None, 0)
                    data = ctypes.create_string_buffer(size)
                    raw.FPDFTextObj_GetText(one, text, ctypes.cast(data, ctypes.POINTER(ctypes.c_ushort)), size)
                    count += len(re.sub(r"\s", "", data.raw.decode("utf-16-le", "ignore").rstrip("\0")))
                    if count >= 50:
                        break
            text.close()
            page.close()
            return count >= 50
        except self.error:
            return False

    def page(self, number: int):
        try:
            page = self.file[number - 1]
            width, height = page.get_size()
            scale = min(DPI / 72, (LARGEST / max(1, width * height)) ** .5)   # 大图纸不按原大小画，否则一页就占满内存
            image = page.render(scale=scale).to_pil().convert("RGB")
            page.close()
            return image
        except (self.error, ValueError, OSError):
            raise FileProblem("damaged", "这一页坏了，画不出来。") from None

    def close(self) -> None:
        self.file.close()


def open_pages(source):
    """source 是已经打开的文件。"""
    source.seek(0)
    head = source.read(1024)
    if b"%PDF-" in head:
        return Pdf(source)
    return Photo(source) if head[4:12] in HEIC else Images(source)
