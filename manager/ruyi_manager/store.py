"""把一个版本要用的 Python 和模型备进它自己的文件夹。本机已有一模一样的就直接沿用，缺的才下载。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import errno
import re
import http.client
import os
from pathlib import Path
import socket
import shutil
import ssl
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .fsops import ManagerError, copy_checked, digest, link_or_copy, long, plain, require_plain, read_json, step, write_json
from .home import Home
from .package import Package, file_table


class Report:
    """进度。界面换一个子类；测试用这个安静的。"""

    def say(self, text: str) -> None: ...

    def begin(self, label: str, total: int) -> None: ...

    def tick(self, count: int) -> None: ...

    def connecting(self, where: str) -> None: ...

    def end(self) -> None: ...


def compare(folder: Path, files: dict, deep: bool, what: str) -> list[str]:
    """和清单比。快查只看在不在、大小对不对；细查重算摘要。最多说五条。"""
    def look(item):
        name, (size, sha) = item
        try:
            if os.stat(long(folder / name)).st_size != size or deep and digest(folder / name) != sha:
                return "%s 的文件不对：%s" % (what, name)
        except OSError:
            return "%s 缺少文件：%s" % (what, name)
        return None
    with ThreadPoolExecutor(4) as pool:
        return [x for x in pool.map(look, files.items()) if x][:5]


# ── Python ──────────────────────────────────────────────────────────────

def bundled_python() -> Path:
    """管理器自带的那份：它现在就在用的解释器，旁边有 python.json 写着每个文件的摘要。"""
    return Path(os.environ.get("RUYI_MANAGER_PYTHON_SOURCE") or Path(sys.executable).parent)


def python_listing(folder: Path):
    try:
        listing = read_json(folder / "python.json")
        file_table(listing["files"], "python.json")
        return listing
    except (ValueError, TypeError, KeyError, AttributeError, ManagerError):
        return None


def python_sources(home: Home, version: str):
    places = [bundled_python(), *home.root.glob("components/*/*/python"), *home.root.glob("manager/*/python")]
    for source in places:
        listing = python_listing(source)
        if listing and listing.get("version") == version:
            yield source, listing


def put_python(home: Home, version: str, target: Path, report: Report) -> None:
    """复制，不用硬链接：正在运行的 python.exe 会让它的所有硬链接都删不掉。只有二十多 MB。

    自带的那份坏了，就从已经装好的别的版本里找一份好的。"""
    last = None
    for source, listing in python_sources(home, version):
        report.begin("准备 Python %s" % version, sum(v[0] for v in listing["files"].values()))
        try:
            for name, (size, sha) in listing["files"].items():
                with open(long(source / name), "rb") as fh:
                    copy_checked(fh, target / name, size, sha, report.tick, name)
                step("python:file")
            write_json(target / "python.json", listing, "python.json")
            report.end()
            return
        except (OSError, ManagerError) as exc:
            last = exc
    if last is None and python_listing(bundled_python()):
        raise ManagerError("python_version", "这个组件要 Python %s，管理器带的是另一个版本。请换一个匹配的组件管理器。" % version)
    raise ManagerError("manager_incomplete", "组件管理器的文件不全或已损坏，自带的 Python 不能用。请重新解压整个压缩包，再双击里面的「组件管理器.cmd」。")


# ── 模型 ─────────────────────────────────────────────────────────────────

def places_for(home: Home, cid: str, model: dict) -> list[Path]:
    """本机哪些文件夹里可能有这个模型：各组件各版本自己的那份，以及各组件在管理器来之前的安装。"""
    out = sorted(home.root.glob("components/*/*/models/" + model["id"])) if home.owned() else []
    for other in dict.fromkeys([cid, *home.components()]):
        env = ((home.old_record(other) or {}).get("run") or {}).get("env")
        for value in (env.values() if isinstance(env, dict) else ()):
            folder = Path(str(value))
            if folder.is_absolute() and folder.is_dir():
                out += [folder, *(p for p in folder.iterdir() if p.is_dir())]
    return out


def near(home: Home, cid: str, model: dict, name: str) -> list[Path]:
    """大小对得上的候选，还没有算摘要。"""
    size, sha = model["files"][name]
    out = []
    for path in [home.downloads / sha, home.downloads / (sha + ".ruyi"), *(p / name for p in places_for(home, cid, model))]:
        try:
            if os.stat(long(path)).st_size == size:
                out.append(path)
        except OSError:
            continue
    return out


def find(home: Home, cid: str, model: dict, name: str, known: dict):
    """本机上完好的一份，没有就回 None。known 记着刚算过的摘要：几个 GB 的模型，问用户之前算过，装的时候就不再算。"""
    for path in near(home, cid, model, name):
        try:
            info = os.stat(long(path))
            key = (str(path), info.st_size, info.st_mtime_ns)
            if key not in known:
                known[key] = digest(path)
        except OSError:
            continue
        if known[key] == model["files"][name][1]:
            return path
    return None


def at_hand(home: Home, cid: str, package: Package, model: dict, known: dict) -> bool:
    """不联网能不能凑齐这个模型。"""
    return all(package.has("models/%s/%s" % (model["id"], n)) or find(home, cid, model, n, known) for n in model["files"])


def put_model(home: Home, cid: str, package: Package, model: dict, target: Path, network: bool, report: Report, known: dict) -> bool:
    """把一个模型备进 target。回 False 表示它是可选的、这次没有拿到；必需的拿不到就报错。"""
    report.begin("准备模型 " + model["name"], sum(v[0] for v in model["files"].values()))
    for name, (size, sha) in model["files"].items():
        packed = "models/%s/%s" % (model["id"], name)
        if package.has(packed):
            with package.open(packed) as fh:
                copy_checked(fh, target / name, size, sha, report.tick, name)
        elif source := find(home, cid, model, name, known):
            link_or_copy(source, target / name, size, sha, report.tick)
        elif network and model["urls"]:
            link_or_copy(download(home, model, name, report), target / name, size, sha)
        else:
            report.end()
            if model.get("optional"):
                return False
            raise ManagerError("model_missing", "缺少模型「%s」（约 %d MB）。这个包里没有带，本机也没有完好的一份。联网后重试，或换带模型的离线包。"
                               % (model["name"], sum(v[0] for v in model["files"].values()) // 1048576))
        step("model:file")
    report.end()
    return True


def clear_download(home, sha, *, marked=True) -> int:
    if not re.fullmatch(r"[a-f0-9]{64}(?:\.ruyi)?", sha):
        return 0
    marker = home.downloads / ("." + sha + ".ruyi-download")
    if marked and (not plain(marker) or not marker.is_file()):
        return 0
    removed, done = 0, True
    try:
        names = set(os.listdir(long(home.downloads)))   # Windows 不分大小写：只动名字一字不差的
    except OSError:
        return 0
    for end in ("", ".part", ".whole"):
        path = home.downloads / (sha + end)
        if path.name not in names:
            continue
        removed += _remove_download(path, single_link=not marked)
        if os.path.lexists(long(path)):
            done = False
    if marked and done:
        remove_file(marker)
    return removed


def _remove_download(path: Path, *, single_link: bool = False) -> int:
    """删掉一个核对过的普通文件，只有真删掉了才计它的字节。链接、目录和多硬链接文件不动。"""
    try:
        if not plain(path):
            return 0
        info = os.lstat(long(path))
        if not stat.S_ISREG(info.st_mode) or single_link and info.st_nlink != 1:
            return 0
        remove_file(path)
    except OSError:
        return 0
    return 0 if os.path.lexists(long(path)) or info.st_nlink > 1 else info.st_size   # 还有别的名字指着它，没腾出地方


def clear_legacy_downloads(home) -> int:
    """0.1.5 没写标记：逐项核对并删枚举到的原名，不拼兄弟路径；链接和多硬链接文件跳过。"""
    removed = 0
    try:
        paths = list(home.downloads.iterdir())
    except OSError:
        return 0
    for path in paths:
        if not re.fullmatch(r"[a-f0-9]{64}(?:\.ruyi)?(?:\.part|\.whole)?", path.name):
            continue
        removed += _remove_download(path, single_link=True)
    return removed


def forget_downloads(home: Home, model: dict) -> None:
    for _size, sha in model["files"].values():
        clear_download(home, sha)
        clear_download(home, sha + ".ruyi")


def remove_file(path) -> None:
    if not plain(path):
        return
    try:
        os.unlink(long(path))
    except OSError:
        pass


ORIGINAL = "https://huggingface.co/"
SITES = ("huggingface.co", "modelscope.cn", "hf-mirror.com")   # 清单里写着的
WAIT = 20   # 连不上、或者连上了一直不来东西，等这么多秒
BREAKS = 5   # 一个网站断开这么多次，还有别处就换


def connect(address, timeout, source_address=None):
    """一个网站常有好几个地址，缺省是每个都等满：四个就是一分多钟。这里合起来只等一份。"""
    places = socket.getaddrinfo(*address, 0, socket.SOCK_STREAM)
    until, last = time.monotonic() + timeout, OSError("没有地址")
    for number, (family, kind, protocol, _name, place) in enumerate(places):
        sock = None
        try:
            sock = socket.socket(family, kind, protocol)   # 没有 IPv6 的电脑上，这一步就会失败
            sock.settimeout(max(.1, (until - time.monotonic()) / (len(places) - number)))
            sock.connect(place)
            sock.settimeout(timeout)
            return sock
        except OSError as exc:
            last = exc
            if sock:
                sock.close()
    raise last


class Plain(http.client.HTTPConnection):
    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self._create_connection = connect


class Secure(http.client.HTTPSConnection):
    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self._create_connection = connect


class PlainHandler(urllib.request.HTTPHandler):
    def http_open(self, request):
        return self.do_open(Plain, request)


class SecureHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(Secure, request, context=ssl.create_default_context())


def fetch(request):
    """和 urlopen 一样（代理、转向、核对证书），只是连接时不会一个地址一个地址地等下去。"""
    return urllib.request.build_opener(PlainHandler, SecureHandler).open(request, timeout=WAIT)


def host(url: str) -> str:
    at = urllib.parse.urlsplit(url)
    return (at.hostname or "") + (":%d" % at.port if at.port else "")


def site(text: str) -> str:
    """用户想先去哪里下。看不懂的直说，不能悄悄当没写。"""
    text = text.strip().rstrip("/")
    try:
        if text in SITES or text.startswith("https://") and host(text) and "@" not in text:
            return text
    except ValueError:
        pass
    raise ManagerError("site", "看不懂这个下载网站：%s。可以写 modelscope.cn、huggingface.co、hf-mirror.com，或者另一个 Hugging Face 镜像的 https:// 地址。" % text.split("@")[-1])


def addresses(home: Home, urls: list) -> list[str]:
    """去哪里下，先后排好：用户挑的在最前，这一次装的时候没有回应过的在最后。

    用户挑的可以是清单里的网站（modelscope.cn），也可以是 Hugging Face 的另一个镜像（https://……，或环境变量 HF_ENDPOINT）。
    哪里下的都要和清单里的摘要一样，所以镜像给错了也不会装上。"""
    try:
        wish = home.source or site(os.environ.get("HF_ENDPOINT") or "")
    except ManagerError:   # 别的程序设的环境变量，用不了就不用
        wish = ""
    out = list(urls)
    if wish.startswith("https://") and host(wish) not in map(host, out):
        out = [wish + "/" + u[len(ORIGINAL):] for u in out if u.startswith(ORIGINAL)][:1] + out
    first = host(wish) if "://" in wish else wish
    return sorted(out, key=lambda u: (host(u) in home.silent, host(u) != first))   # 排序是稳的：其余照清单的先后


def length(path: Path) -> int:
    try:
        return os.stat(long(path)).st_size
    except FileNotFoundError:
        return 0


def download(home: Home, model: dict, name: str, report: Report) -> Path:
    """从模型的原站或镜像下载，断了接着下。放在 downloads/<摘要>，核对过才算数。

    已经下好的那一截（.part）只会变长：接不下去的回答先放在旁边（.whole），比它长、而且说了自己有多长，才换掉它。
    一个网站老是断开，就先去下一个；它这一趟有进展的话，排到最后还能再来。一定会停：每再来一趟都要多下一截，内容不对最多从头来三次。"""
    try:
        return _download(home, model, name, report)
    except OSError as exc:
        full = exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or getattr(exc, "winerror", 0) in (39, 112, 1295)
        why = "磁盘空间或配额不足 / Disk or quota full" if full else "无法写入下载目录 / Storage error"
        raise ManagerError("disk_full" if full else "storage_error", "%s: %s (%s)" % (why, home.downloads, exc)) from exc


class Interrupted(Exception):
    """Only transport failures participate in retries."""


def _download(home, model, name, report):
    size, sha = model["files"][name]
    require_plain(home.downloads)
    os.makedirs(long(home.downloads), exist_ok=True)
    # 没有标记的分片可以借来续传，但不能改写或删除原件。
    prefix = None
    for stem in (sha, sha + ".ruyi"):
        done, part, whole = (home.downloads / (stem + end) for end in ("", ".part", ".whole"))
        marker = home.downloads / ("." + stem + ".ruyi-download")
        for path in (marker, done, part, whole):
            require_plain(path)
        if any(p.exists() and (not p.is_file() or p.stat().st_nlink != 1) for p in (part, whole)):
            continue
        if marker.is_file():
            break
        if not any(p.exists() for p in (marker, done, part, whole)):
            marker.touch(exist_ok=False)
            if prefix:
                with open(long(prefix), "rb") as src, open(long(part), "xb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            break
        if stem == sha and 0 < length(part) <= size:
            prefix = part
    else:
        raise ManagerError("download_conflict", "已有未登记的文件，已保留 / Untracked download kept: %s" % home.downloads)
    places, last, counted, wrong, most = addresses(home, model["urls"]), "", 0, 0, length(part)   # counted：这个文件已经报过多少进度
    sites = {host(address) for address in places}
    while places and wrong < 4:
        address = places.pop(0)
        url, where, tries, breaks, moved = address.replace("{file}", urllib.parse.quote(name)), host(address), 0, 0, False
        while tries < 3 and wrong < 4 and not (places and breaks == BREAKS):
            tries, breaks, answered = tries + 1, breaks + 1, False
            if length(part) > size:
                os.unlink(long(part))
            have = length(part)
            try:
                if have < size:
                    report.connecting(where)
                    request = urllib.request.Request(url, headers={"User-Agent": "ruyi-manager/" + __version__, **({"Range": "bytes=%d-" % have} if have else {})})
                    with fetch(request) as answer:
                        answered = True
                        on = (answer.headers.get("Content-Range") or "").startswith("bytes %d-" % have)   # 魔搭的小文件接着给的时候，状态写的是 200
                        got, told = have if have and (on or answer.status == 206) else 0, answer.headers.get("Content-Length") or ""
                        fits = int(told) == size - got if told.isdigit() else not got or on
                        if not fits:   # 登录页、错误页之类：一个字节都不要
                            raise Interrupted("对方给的不是这个文件")
                        into = part if got or (not have and told.isdigit()) else whole
                        saved = False
                        try:
                            with open(long(into), "ab" if got else "wb") as out:
                                report.tick(got - counted)
                                counted = got
                                while got < size:
                                    try:
                                        block = answer.read1(min(1 << 18, size - got))
                                    except (OSError, http.client.HTTPException):
                                        # 连接断了，仍把已收到的字节落盘。落盘失败则保留原分片。
                                        break
                                    if not block:
                                        break
                                    out.write(block)
                                    got += len(block)
                                    report.tick(got - counted)
                                    counted = got
                                out.flush()
                                os.fsync(out.fileno())
                            saved = True
                        finally:
                            if into == whole:
                                if saved and (got == size or told.isdigit() and got > have):
                                    os.replace(long(whole), long(part))
                                else:
                                    remove_file(whole)
                step("download:part")
                if length(part) < size:
                    raise Interrupted("连接中断")
                if digest(part) == sha:
                    os.replace(long(part), long(done))
                    step("download:done")
                    return done
                os.unlink(long(part))
                last, most, wrong = "下载到的文件和清单不一致", 0, wrong + 1
            except (OSError, Interrupted, http.client.HTTPException, ValueError) as exc:
                if (answered or have >= size) and isinstance(exc, OSError):
                    raise
                last = str(getattr(exc, "reason", None) or exc or type(exc).__name__)[:200]
                if isinstance(exc, urllib.error.HTTPError):
                    if exc.code in (401, 403, 404, 410):
                        break
                elif not answered:   # 连都连不上：还有别的地方就马上换，后面的文件也先不去那里
                    home.silent.add(where)
                    if places:
                        report.say("%s 没有回应，改从 %s 下载。" % (where, host(places[0])))
                        break
            if length(part) > most + (1 << 14):   # 有进展的不算失败
                tries, most, moved = 0, length(part), True
        else:
            if places and moved:
                report.say("%s 老是断开，改从 %s 接着下。" % (where, host(places[0])))
                places.append(address)
    raise ManagerError("download_failed", "模型文件 %s 下载失败：%s。已下好的部分会留着，重试时接着下。%s" % (name, last.rstrip("。. "), "哪个网站都没有回应，请先看看这台电脑能不能上网。" if sites <= home.silent else ""))
