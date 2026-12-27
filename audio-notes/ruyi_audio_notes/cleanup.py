"""Remove only this studio's job files. Unknown entries keep their parent in place."""
import os
from pathlib import Path
import re
import stat


def plain(path):
    path = Path(os.path.abspath(path))
    try:
        for part in (*reversed(path.parents), path):
            if part == part.parent:
                continue
            info = part.lstat()
            if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
                    or stat.S_ISDIR(info.st_mode) and os.path.ismount(part)):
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


def remove_tree(folder, retained=None):
    """成品目录只有一层。其他文件和子目录都保留。"""
    if retained is None:
        retained = []
    job = folder.parent
    if (folder.name not in ("notes", "notes.tmp") or job.parent.name != "jobs"
            or not re.fullmatch("[0-9a-f]{32}", job.name) or not plain(folder)):
        return False
    try:
        if not folder.exists():
            return True
        if not folder.is_dir():
            retained.append(folder)
            return False
        for path in folder.iterdir():
            if re.fullmatch(r"(?:transcript|part-\d+)\.(?:txt|json|srt|vtt)", path.name) and plain(path) and path.is_file():
                path.unlink()
            else:
                retained.append(path)
        folder.rmdir()
        return True
    except OSError:
        return False
