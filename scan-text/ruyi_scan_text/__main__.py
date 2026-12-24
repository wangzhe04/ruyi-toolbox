"""入口。没有参数是 MCP 服务；worker 是它自己起的工人；doctor 是体检。"""
from __future__ import annotations

import os
from pathlib import Path
import sys

from . import __version__

STUDIO = "RUYI_SCAN_TEXT_STUDIO"


def studio():
    from .jobs import Studio
    folder = os.environ.get(STUDIO) or ""
    if not os.path.isabs(folder):
        print("没有写明作品文件夹（%s）。请用组件管理器安装。" % STUDIO, file=sys.stderr)
        raise SystemExit(2)
    Path(folder).mkdir(parents=True, exist_ok=True)
    return Studio(folder)


def doctor() -> int:
    """真的载入模型，读一页自带的字，再走一遍 PDF。不读用户的文件。"""
    import io
    from PIL import Image
    from . import see
    from .lines import arrange
    from .pages import FileProblem, open_pages
    print("scan-text %s" % __version__)
    paper = io.BytesIO()
    with Image.open(Path(__file__).with_name("check.png")) as sheet:
        sheet.convert("RGB").save(paper, "PDF", resolution=200)
    try:
        eyes = see.make()
        book = open_pages(paper)
        text = " ".join(line["text"] for line in arrange(eyes.page(book.page(1))))
        book.close()
    except (see.ModelError, FileProblem) as exc:
        print(exc, file=sys.stderr)
        return 1
    if "1,234.56" not in text or "2026" not in text:
        print("对着自带的一页字没有读对，模型不正常。", file=sys.stderr)
        return 1
    print("模型和 PDF 都正常。")
    return 0


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if what == "doctor":
        return doctor()
    if what == "worker":
        from .work import main as work
        return work(studio())
    if what == "serve":
        from .server import Server, Service
        code = Server(Service(studio())).run()
        sys.stdout.flush()
        os._exit(code)   # 不等还在等状态的线程
    print("只认 serve、worker、doctor。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
