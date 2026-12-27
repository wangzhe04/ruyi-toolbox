"""自己写的 .xlsx：结构合规范、内容原样回来、同样的输入同样的字节。"""
import io
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image

from ruyi_scan_text import xlsx

M = "{%s}" % xlsx.MAIN
R = "{%s}" % xlsx.LINKS


def jpeg(size=(40, 20)):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, "JPEG")
    return out.getvalue()


def example(out):
    with xlsx.Book(out, [("第1页 表1", False), ("A & B", True)]) as book:
        bold, money = book.style(bold=True, fill="FFF2A8", border="808080", wrap=True), book.style(shown='"¥"#,##0.00')
        book.add([100, 50.5], [(20, {0: ("标题 <1> & \"2\"\n第二行", bold), 1: (None, bold)}), (15, {0: (("n", "-1234.50"), money), 1: ("=1+1", 0)}), (900, {1: (" a_x0041_b\x07", 0)})], [(0, 0, 1, 2)])
        book.add([30] * 28, [(10, {27: ("x", 0)}), (12, {})], (), [(jpeg(), (0, 2), 3, "图 \"一\""), (jpeg(), (1, 2), 1, "")])


class Writing(unittest.TestCase):
    def setUp(self):
        self.out = io.BytesIO()
        example(self.out)
        self.zip = zipfile.ZipFile(self.out)
        self.addCleanup(self.zip.close)

    def tree(self, name):
        return ElementTree.fromstring(self.zip.read(name))

    def test_every_part_is_declared_linked_and_well_formed(self):
        names = set(self.zip.namelist())
        self.assertEqual(self.zip.namelist()[0], "[Content_Types].xml", "programs that look at the first entry know the kind")
        types = self.tree("[Content_Types].xml")
        declared = {e.get("PartName").lstrip("/") for e in types if e.tag.endswith("Override")}
        self.assertEqual(declared, {n for n in names if n.endswith(".xml") and not n.startswith("[")})
        for name in names:
            if name.endswith((".xml", ".rels")):
                self.tree(name)
            if name.endswith(".rels"):   # 指着的东西都在
                base = Path(name).parent.parent
                for link in self.tree(name):
                    target = (base / link.get("Target")).as_posix()
                    while "/../" in target:
                        head, _, tail = target.partition("/../")
                        target = head.rpartition("/")[0] + "/" + tail
                    self.assertIn(target.lstrip("./"), names, name)

    def test_what_was_written_comes_back(self):
        sheet = self.tree("xl/worksheets/sheet1.xml")
        cells = {c.get("r"): c for c in sheet.iter(M + "c")}
        text = lambda c: "".join(t.text or "" for t in c.iter(M + "t"))  # noqa: E731
        self.assertEqual(text(cells["A1"]), "标题 <1> & \"2\"\n第二行")
        self.assertEqual((cells["A2"].get("t"), cells["A2"].find(M + "v").text), (None, "-1234.50"))
        self.assertEqual((cells["B2"].get("t"), text(cells["B2"]), cells["B2"].find(M + "f")), ("inlineStr", "=1+1", None), "never a formula")
        self.assertEqual(text(cells["B3"]), " a_x005F_x0041_b")
        self.assertEqual([m.get("ref") for m in sheet.iter(M + "mergeCell")], ["A1:B1"])
        self.assertEqual([r.get("ht") for r in sheet.iter(M + "row")], ["20.00", "15.00", "409.00"])
        self.assertEqual([e.tag.partition("}")[2] for e in sheet], ["sheetViews", "sheetFormatPr", "cols", "sheetData", "mergeCells", "pageMargins"], "the order is part of the standard")
        self.assertEqual([e.tag.partition("}")[2] for e in self.tree("xl/worksheets/sheet2.xml")][-1], "drawing")
        self.assertIn("AB1", [c.get("r") for c in self.tree("xl/worksheets/sheet2.xml").iter(M + "c")])
        self.assertEqual([s.get("name") for s in self.tree("xl/workbook.xml").iter(M + "sheet")], ["第1页 表1", "A & B"])

    def test_styles_point_at_what_is_there(self):
        styles = self.tree("xl/styles.xml")
        self.assertEqual([e.tag.partition("}")[2] for e in styles], ["numFmts", "fonts", "fills", "borders", "cellStyleXfs", "cellXfs", "cellStyles"])
        count = {name: len(styles.find(M + name)) for name in ("fonts", "fills", "borders", "cellXfs")}
        for name in count:
            self.assertEqual(int(styles.find(M + name).get("count")), count[name])
        formats = {f.get("numFmtId"): f.get("formatCode") for f in styles.iter(M + "numFmt")}
        for xf in styles.find(M + "cellXfs"):
            self.assertLess(int(xf.get("fontId")), count["fonts"])
            self.assertLess(int(xf.get("fillId")), count["fills"])
            self.assertLess(int(xf.get("borderId")), count["borders"])
            self.assertTrue(xf.get("numFmtId") == "0" or xf.get("numFmtId") in formats)
        used = {int(c.get("s")) for n in (1, 2) for c in self.tree("xl/worksheets/sheet%d.xml" % n).iter(M + "c")}
        self.assertLess(max(used), count["cellXfs"])
        self.assertEqual(list(formats.values()), ['"¥"#,##0.00'])

    def test_pictures_lie_on_their_cells(self):
        anchors = [[int(n.text) for n in anchor.iter() if n.tag.endswith(("}col", "}row"))] for anchor in self.tree("xl/drawings/drawing1.xml")]
        self.assertEqual(anchors, [[0, 0, 3, 2], [0, 1, 1, 2]])
        self.assertEqual([self.zip.read("xl/media/image%d.jpeg" % n)[:3] for n in (1, 2)], [b"\xff\xd8\xff"] * 2)

    def test_the_same_bytes_every_time(self):
        again = io.BytesIO()
        example(again)
        self.assertEqual(again.getvalue(), self.out.getvalue())

    def test_openpyxl_reads_it(self):
        """有这个库的电脑上，再让它打开一次。组件自己不用它。"""
        try:
            import openpyxl
        except ImportError:
            self.skipTest("needs openpyxl")
        book = openpyxl.load_workbook(self.out)
        first, second = book.worksheets
        self.assertEqual((first["A2"].value, first["A2"].number_format, first["B2"].data_type), (-1234.5, '"¥"#,##0.00', "s"))
        self.assertEqual((first["A1"].fill.fgColor.rgb, first["A1"].alignment.wrapText, len(second._images)), ("FFFFF2A8", True, 2))

    def test_a_book_that_breaks_off_is_not_left_open(self):
        with self.assertRaises(ValueError):
            with xlsx.Book(io.BytesIO(), [("a", False), ("b", False)]) as book:
                book.add([], [])
        with self.assertRaises(ZeroDivisionError):
            with xlsx.Book(io.BytesIO(), [("a", False)]) as book:
                1 / 0
        self.assertIsNone(book.zip.fp)


class Names(unittest.TestCase):
    def test_columns(self):
        self.assertEqual([xlsx.column(n) for n in (0, 25, 26, 51, 52, 701, 702)], ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"])

    def test_sheet_names(self):
        self.assertEqual(xlsx.sheet_name("a/b:c?[1]*"), "a b c  1")
        self.assertEqual(xlsx.sheet_name("表1", ["表1", "表1 (2)"]), "表1 (3)")
        self.assertEqual(len(xlsx.sheet_name("长" * 40, ["长" * 31])), 31)
        self.assertEqual(xlsx.sheet_name("'"), "1")


if __name__ == "__main__":
    unittest.main()
