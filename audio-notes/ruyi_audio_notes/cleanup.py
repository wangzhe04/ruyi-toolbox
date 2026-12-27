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
        raise OSError("链接或挂载点 / Link or mount")
    return path


DIRECTORIES = re.compile(r"notes(?:\.tmp)?")


def remove_tree(folder):
    """A failed or unsafe removal is visible to _erase, which checks for leftovers."""
    if not plain(folder):
        return False
    job = next((p for p in (folder, *folder.parents) if p.parent.name == "jobs" and re.fullmatch("[0-9a-f]{32}", p.name)), None)
    if not job or folder != job and not DIRECTORIES.fullmatch(folder.relative_to(job).as_posix()):
        return False
    try:
        if not folder.exists():
            return True
        for path in folder.iterdir():
            if not plain(path):
                continue
            name = path.relative_to(job).as_posix()
            if path.is_dir():
                if DIRECTORIES.fullmatch(name):
                    remove_tree(path)
            elif re.fullmatch(r"notes(?:\.tmp)?/(?:transcript|part-\d+)\.(?:txt|json|srt|vtt)", name):
                path.unlink()
        folder.rmdir()
        return True
    except OSError:
        return False
