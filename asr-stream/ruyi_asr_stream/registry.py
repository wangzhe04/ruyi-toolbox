"""向如意登记本组件（登记约定 docs/00-component-registry.md；与 asr-shim 同一模具）。

register：先自检（解释器在、用它真 import 得了依赖、工作目录对、模型目录里 tokens + encoder/decoder/joiner 都在且非零字节），
过了才原子写登记文件。
自检不过就【绝不】写：登记文件存在 = 如意会去执行它。
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import COMPONENT_ID, COMPONENT_NAME_TAG, DEFAULT_MODEL_NAME, DEFAULT_OFFLINE_MODEL_NAME, __version__

SCHEMA = 1
DISPLAY_NAME = "本地实时语音识别（流式，sherpa-onnx）"
DIR_ENV = "RUYI_TOOLBOX_COMPONENTS_DIR"
DEFAULT_PORT = 8791
# 登记前用【登记里的那个解释器】真 import 一遍跑起来要的依赖（pyproject 的 dependencies）。
IMPORT_CHECK = ("numpy", "sherpa_onnx")
IMPORT_CHECK_TIMEOUT_SEC = 120
# 如意读登记时只认这个范围的 service.port（范围外的整份当作没装、静默跳过），所以写入前就拒
PORT_MIN, PORT_MAX = 1024, 65535
# 每个组件都要写明的事（约定 §2.5），和 package.json 一致。前两项是对用户的承诺：改了代码要重新核对，日志、缓存、报错都算。
# 少了 sendsOut，如意在隐私保护打开时就不把录音交过来。
STATES = {"storesText": False, "sendsOut": False, "needs": {"workbench": "3.0.0", "contract": [1, 1]}}
WEIGHTS = {"sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20": ("Streaming Zipformer zh-en 2023-02-20", "Apache-2.0"),
           "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17": ("SenseVoice Small", "FunASR Model License 1.1")}


def licences(model_dirs) -> list[dict]:
    """自己的程序一行，登记了的模型各一行。看文件夹，不看名字：下载脚本换了模型，名字仍是缺省的。认不出的不替它写许可。
    运行库是用户自己装的，版本不一定（旧的 sherpa-onnx 1.x 里有 GPL 的 espeak-ng），所以这里不替它们说；组件包里逐个写明。"""
    names = [os.path.basename(os.path.normpath(d)).lower() for d in model_dirs if d]
    return [{"part": "code", "name": COMPONENT_ID, "licence": "Apache-2.0"},
            *({"part": "weights", "name": WEIGHTS[n][0], "licence": WEIGHTS[n][1]} for n in names if n in WEIGHTS)]


def components_dir(env=None) -> Path:
    env = os.environ if env is None else env
    override = str(env.get(DIR_ENV, "")).strip()
    if override:
        return Path(override)
    return Path(str(env.get("RUYI_TOOLBOX_HOME", "")).strip() or Path.home() / ".ruyi-toolbox") / "components"


def registration_path(env=None) -> Path:
    return components_dir(env) / (COMPONENT_ID + ".json")


class CheckResult:
    def __init__(self, problems: list[str]):
        self.problems = problems
        self.ok = not problems


def self_check(python_exe: str, cwd: str, model_dir: str, offline_model_dir: str = "") -> CheckResult:
    problems: list[str] = []
    # 131c：离线模型目录是可选的；给了就必须是对的（登记文件存在 = 如意会去执行它）。
    if offline_model_dir:
        if not os.path.isabs(offline_model_dir):
            problems.append("离线模型目录不是绝对路径：%r" % offline_model_dir)
        else:
            problems.extend(offline_model_problems(offline_model_dir))
    if not python_exe or not os.path.isabs(python_exe):
        problems.append("解释器不是绝对路径：%r" % python_exe)
    elif not os.path.isfile(python_exe):
        problems.append("解释器不存在：%s" % python_exe)
    if not cwd or not os.path.isabs(cwd):
        problems.append("工作目录不是绝对路径：%r" % cwd)
    elif not os.path.isdir(cwd):
        problems.append("工作目录不存在：%s" % cwd)
    elif not os.path.isfile(os.path.join(cwd, "ruyi_asr_stream", "__init__.py")):
        problems.append("工作目录里没有 ruyi_asr_stream 包：%s" % cwd)
    if not model_dir:
        problems.append("没给模型目录（--model-dir 或 RUYI_ASR_STREAM_MODEL_DIR）")
    elif not os.path.isabs(model_dir):
        problems.append("模型目录不是绝对路径：%r" % model_dir)
    else:
        problems.extend(stream_model_problems(model_dir))
    if python_exe and os.path.isabs(python_exe) and os.path.isfile(python_exe):
        why = import_problem(python_exe, cwd)
        if why:
            problems.append(why)
    return CheckResult(problems)


def stream_model_problems(model_dir: str) -> list[str]:
    """流式模型目录下全了没有（download-model.ps1 的「已下载」判据也调它，同一口径）：
    resolve_model_files 实际会挑中的 tokens / encoder / decoder / joiner 个个都在、非零字节。回空列表＝下全了。"""
    from .engine import resolve_model_files  # noqa: PLC0415

    try:
        files = resolve_model_files(model_dir)
    except FileNotFoundError as exc:
        return [str(exc)]
    return _empty_files_problem(files, ("tokens", "encoder", "decoder", "joiner"), model_dir)


def offline_model_problems(model_dir: str) -> list[str]:
    """离线（SenseVoice）模型目录下全了没有：会挑中的 tokens 与 model*.onnx 都在、非零字节。"""
    from .engine import resolve_offline_model_files  # noqa: PLC0415

    try:
        files = resolve_offline_model_files(model_dir)
    except FileNotFoundError as exc:
        return [str(exc)]
    return _empty_files_problem(files, ("tokens", "model"), model_dir)


def _empty_files_problem(files: dict, keys: tuple, model_dir: str) -> list[str]:
    empty = []
    for k in keys:
        try:
            size = os.path.getsize(files[k])
        except OSError:
            size = 0
        if size <= 0:
            empty.append(os.path.basename(files[k]))
    if not empty:
        return []
    return ["模型文件 %s 是 0 字节（下载或解压中断？）：%s —— 重跑 scripts/download-model.ps1" % ("、".join(empty), model_dir)]


def import_problem(python_exe: str, cwd: str = "") -> str | None:
    """用登记里的那个解释器（如意就用它起服务）在子进程里 import 一遍 IMPORT_CHECK。过了回 None，没过回一句人话。"""
    mods = "、".join(IMPORT_CHECK)
    try:
        r = subprocess.run(
            [python_exe, "-c", "import " + ", ".join(IMPORT_CHECK)],
            cwd=cwd if cwd and os.path.isdir(cwd) else None,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=IMPORT_CHECK_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        return "解释器 %s 在 %d 秒内没 import 完依赖（%s）" % (python_exe, IMPORT_CHECK_TIMEOUT_SEC, mods)
    except OSError as exc:
        return "解释器 %s 跑不起来：%s" % (python_exe, exc)
    if r.returncode != 0:
        lines = [ln.strip() for ln in r.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
        why = lines[-1][:300] if lines else "退出码 %d" % r.returncode
        return "解释器 %s 里 import 不了依赖（%s）：%s —— 先跑 scripts/install.ps1" % (python_exe, mods, why)
    return None


def build_record(*, python_exe: str, cwd: str, model_dir: str, model_name: str, port: int,
                 offline_model_dir: str = "", offline_model_name: str = DEFAULT_OFFLINE_MODEL_NAME) -> dict:
    env: dict[str, str] = {"RUYI_ASR_STREAM_MODEL_DIR": model_dir}
    if model_name and model_name != DEFAULT_MODEL_NAME:
        env["RUYI_ASR_STREAM_MODEL"] = model_name
    provides = [{"type": "asr-stream", "basePath": "/v1", "model": model_name or DEFAULT_MODEL_NAME}]
    if offline_model_dir:
        # 131c：同一个进程同时提供整段识别（SenseVoice）—— 如意会生成一个带两种标记模型的服务商，
        # 「整段识别」候选里就多了一个不要显卡的本地选项。
        env["RUYI_ASR_STREAM_OFFLINE_MODEL_DIR"] = offline_model_dir
        if offline_model_name and offline_model_name != DEFAULT_OFFLINE_MODEL_NAME:
            env["RUYI_ASR_STREAM_OFFLINE_MODEL"] = offline_model_name
        provides.append({"type": "asr", "basePath": "/v1", "model": offline_model_name or DEFAULT_OFFLINE_MODEL_NAME, "protocol": "transcriptions"})
    return {
        "schema": SCHEMA,
        "id": COMPONENT_ID,
        "kind": "service",
        "name": DISPLAY_NAME,
        "version": __version__,
        "run": {
            "command": os.path.abspath(python_exe),
            "args": ["-m", "ruyi_asr_stream"],
            "cwd": os.path.abspath(cwd),
            "env": env,
        },
        "service": {
            "port": int(port),
            "portEnv": "RUYI_ASR_STREAM_PORT",
            "health": "/health",
            "component": COMPONENT_NAME_TAG,
        },
        "provides": provides,
        **STATES,
        "licences": licences([model_dir, offline_model_dir]),
        "registeredAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }


def _first_redirect(path):
    for entry in (*reversed(path.parents), path):
        if entry == entry.parent:
            continue
        try:
            info = entry.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or os.path.ismount(entry):
            return entry
    return None


def _check_path(path):
    path = Path(os.path.abspath(path))
    link = _first_redirect(path)
    if link is None:
        return path
    # 只允许第一个链接直接指向工具箱根目录，或者就是登记目录（它的上一级）搬到了别处；替换后仍检查下级目录。
    root = Path(_package_root()).parent.resolve()
    if link != path and root not in link.parents:
        target = os.readlink(link)
        if os.name == "nt":
            target = target.removeprefix("\\\\?\\")
        if link.parent / target == root:
            moved = root / path.relative_to(link)
        elif link in (path.parent, path.parent.parent):
            moved = link.parent / target / path.relative_to(link)
        else:
            moved = None
        if moved is not None and _first_redirect(moved) is None:
            return moved
    raise OSError("登记路径包含链接或挂载点 / Registration path contains a link or mount")


def write_record(record: dict, path: Path) -> None:
    """UTF-8 无 BOM、LF；先写同目录临时文件再 rename（原子）。"""
    path = _check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".%s." % COMPONENT_ID, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def register(*, model_dir: str = "", model_name: str = DEFAULT_MODEL_NAME, port: int = DEFAULT_PORT,
             python_exe: str = "", cwd: str = "", env=None, out=None,
             offline_model_dir: str = "", offline_model_name: str = DEFAULT_OFFLINE_MODEL_NAME) -> int:
    out = sys.stdout if out is None else out
    python_exe = os.path.abspath(python_exe or sys.executable)
    cwd = os.path.abspath(cwd or _package_root())
    model_dir = os.path.abspath(model_dir) if model_dir else ""
    offline_model_dir = os.path.abspath(offline_model_dir) if offline_model_dir else ""
    if not (isinstance(port, int) and PORT_MIN <= port <= PORT_MAX):
        print("不登记：端口 %r 不在 %d–%d 内（如意只认这个范围，登记了也会被当成没装而跳过）。" % (port, PORT_MIN, PORT_MAX), file=out)
        return 1
    check = self_check(python_exe, cwd, model_dir, offline_model_dir)
    if not check.ok:
        print("自检没过，不登记（登记文件存在 = 如意会去执行它）：", file=out)
        for p in check.problems:
            print("  - " + p, file=out)
        return 1
    record = build_record(python_exe=python_exe, cwd=cwd, model_dir=model_dir, model_name=model_name, port=port,
                          offline_model_dir=offline_model_dir, offline_model_name=offline_model_name)
    path = registration_path(env)
    try:
        write_record(record, path)
    except OSError as exc:
        print("无法写入登记 / Cannot register: %s" % exc, file=out)
        return 4
    print("已登记：%s" % path, file=out)
    print("如意下次启动就会自动发现并拉起它；不想要就 python -m ruyi_asr_stream unregister。", file=out)
    return 0


def _remove_own_record(path):
    """Windows 上读和删除用同一个句柄，核对期间另一个窗口不能替换登记。"""
    path = _check_path(path)
    opener = None
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]

        def opener(name, flags):
            handle = kernel.CreateFileW(name, 0x80010000, 1, None, 3, 0x00200000, None)  # READ | DELETE, OPEN_REPARSE_POINT
            if handle == wintypes.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)

    with open(path, "rb", opener=opener) as stream:
        record = json.load(stream)
        run = record["run"]
        cwd, command, current = Path(run["cwd"]), Path(run["command"]), Path(sys.executable)
        if (record["id"] != COMPONENT_ID or record.get("managedBy")
                or not cwd.is_absolute() or cwd.resolve() != Path(_package_root()).resolve()
                or not command.is_absolute() or command.parent.resolve() / command.name != current.parent.resolve() / current.name):
            return False
        if os.name == "nt":
            delete = wintypes.BOOL(True)
            if not kernel.SetFileInformationByHandle(msvcrt.get_osfhandle(stream.fileno()), 4, ctypes.byref(delete), ctypes.sizeof(delete)):
                raise ctypes.WinError(ctypes.get_last_error())
        elif os.path.samestat(path.lstat(), os.fstat(stream.fileno())):
            path.unlink()
        else:
            return False
    return True


def unregister(env=None, out=None) -> int:
    out = sys.stdout if out is None else out
    path = registration_path(env)
    try:
        if not _remove_own_record(path):
            print("登记属于另一份安装，已保留。 / Another installation is registered. Record kept.", file=out)
            return 4
        print("已撤销登记：%s" % path, file=out)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print("无法确认登记归属，已保留。 / Unknown registration owner. Record kept.", file=out)
        return 4
    except FileNotFoundError:
        print("本来就没登记：%s" % path, file=out)
    except OSError as exc:
        print("撤销登记失败 / Cannot unregister: %s" % exc, file=out)
        return 4
    return 0


def _package_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
