"""Regression cases with invented readings and local, short-lived test jobs."""
from unittest.mock import patch


def test_extras_reset():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text.work import Worker

    with TemporaryDirectory() as folder:
        worker = Worker(None)
        with patch.object(worker, "_tell"):
            for _ in range(3):
                made, _ = worker._extra(Path(folder), Path(folder), "searchable.pdf", "PDF", lambda p: p.write_bytes(b"ok"))
                assert made


def test_extras_bind():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text import work

    with TemporaryDirectory() as folder:
        studio = work.Studio(Path(folder))
        part = studio.folder("one") / "files" / "1" / "text"
        part.mkdir(parents=True)
        files = []
        for role, name in [("data", "text.json"), ("copy", "searchable.pdf"), ("draft", "tables-draft.xlsx")]:
            path = part / name
            path.write_bytes(b'{"pages":[]}')
            files.append({"role": role, "file": name, "name": name, "sha256": work.digest(path)})
        for damaged in ("copy", "draft"):
            path = part / next(f["file"] for f in files if f["role"] == damaged)
            path.write_bytes(b"changed")
            end = dict(state="done", source={"sha256": "a"}, files=files, copy={}, tables={}, **work.facts([]))
            got = work.Worker(studio)._bind("one", [{"path": "a"}], [end])
            assert [f["role"] for f in got["files"][2:]] == (["copy"] if damaged == "draft" else ["draft"])
            assert "problem" in got["documents"][0][work.EXTRAS[damaged]]
            path.write_bytes(b'{"pages":[]}')


def test_cache():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text import work, jobs

    with TemporaryDirectory() as folder:
        studio = jobs.Studio(Path(folder))
        root = studio.folder("a" * 32)
        (root / "text").mkdir(parents=True)
        path = root / "text" / "text.json"
        for reason in ("memory", "failed", "no_table"):
            pages = [{"page": 1, "tables": {"refused": []}}, {"page": 2, "tables": {"refused": [{"why": reason}]}}]
            jobs.write(path, dict(dpi=200, sourceSha256="a", component=work.TABLES_BY, tablesBy=work.TABLES_BY, pages=pages))
            jobs.write(root / "end.json", dict(state="done", source={"sha256": "a"}, files=[dict(file=path.name, sha256=jobs.digest(path))]))
            assert studio.finished("a", work.SEEN_BY, 200, [1, 2]) == pages
            assert studio.finished("a", work.TABLES_BY, 200, [1, 2], "tables") == (pages if reason == "no_table" else None)
            partial = {}
            studio.finished("a", work.TABLES_BY, 200, [1, 2], "tables", partial)
            assert partial[1] == pages[0]
            assert (2 in partial) == (reason == "no_table")
