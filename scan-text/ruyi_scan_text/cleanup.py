"""Remove only this studio's job files. Unknown entries keep their parent in place."""
import os
from pathlib import Path
import re
import stat


def ordinary(path):
    info = path.lstat()
    # Windows volume mount points are reparse points too.
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
                or os.name != "nt" and stat.S_ISDIR(info.st_mode) and os.path.ismount(path))


def plain(path):
    path = Path(os.path.abspath(path))
    try:
        for part in (*reversed(path.parents), path):
            if part == part.parent:
                continue
            if not ordinary(part):
                return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def checked(path):
    if not plain(path):
        raise PermissionError("无法安全访问此路径 / Cannot safely access this path")
    return path


DIRECTORIES = re.compile(r"files(?:/\d+)?|(?:files/\d+/)?(?:text(?:\.tmp)?|copy\.tmp)")
METADATA = re.compile(r"end\.json|progress\.json|spent|cancel|making-(?:searchable|tables-draft)|\.new\.\d+\.[0-9a-f]{8}|\.(?:end|progress)\.json\.\d+\.tmp")


def spent_marker(folder):
    marker = folder / "spent"
    try:
        info = checked(marker).lstat()
        return stat.S_ISREG(info.st_mode) and info.st_size == 0
    except OSError:
        return False


def remove_tree(folder, retained=None):
    """记录主动保留的条目，便于和暂时删不掉的文件区分。"""
    if retained is None:
        retained = []
    if not plain(folder):
        return False
    job = next((p for p in (folder, *folder.parents) if p.parent.name == "jobs" and re.fullmatch("[0-9a-f]{32}", p.name)), None)
    if not job or folder != job and not DIRECTORIES.fullmatch(folder.relative_to(job).as_posix()):
        return False
    try:
        if not folder.exists():
            return True
        if not folder.is_dir():
            retained.append(folder)
            return False
        entries = sorted(folder.iterdir(), key=lambda p: p.name == "spent")
        if folder == job:
            # 请求删掉以前文字就已清空。只收尾，不再进入任何子目录。
            if not spent_marker(folder) or any(not METADATA.fullmatch(p.name) or not ordinary(p) or not p.is_file() for p in entries):
                return False
            for path in entries:
                path.unlink()
            folder.rmdir()
            return True
        for path in entries:
            if not ordinary(path):
                retained.append(path)
                continue
            name = path.relative_to(job).as_posix()
            if path.is_dir():
                if DIRECTORIES.fullmatch(name):
                    remove_tree(path, retained)
                else:
                    retained.append(path)
            elif re.fullmatch(r"(?:files/\d+/)?(?:log\.jsonl|end\.json|progress\.json|spent|cancel|skip|copying|making-(?:searchable|tables-draft)|\.new\.\d+\.[0-9a-f]{8}|\.(?:end|progress)\.json\.\d+\.tmp|(?:text(?:\.tmp)?|copy\.tmp)/(?:text\.(?:txt|json)|searchable(?:-\d+)?\.(?:pdf|layer)|tables-draft(?:-\d+)?\.xlsx))", name):
                path.unlink()
            else:
                retained.append(path)
        folder.rmdir()
        return True
    except OSError:
        return False


def drafts(job):
    yield job / "text.tmp"
    yield job / "copy.tmp"
    files = job / "files"
    if plain(files) and files.is_dir():
        for part in files.iterdir():
            if part.name.isdecimal() and plain(part):
                yield part / "text.tmp"
                yield part / "copy.tmp"
