"""命令和菜单。双击启动没有参数，走菜单；带参数走命令。

    list [--json]                   装了什么
    install 包 [--online] [--with 模型编号] [--older]
    update  [组件] [--online]       用「packages」文件夹里更新的包
    doctor  [组件] [--deep] [--json]
    rollback 组件 [--to 版本|external]
    uninstall 组件 --level registration|program|all [--yes]
    clean                           删掉没下完的下载和下载缓存里已下好的文件
退出码：0 正常；1 没做成；2 体检有问题。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import os
import subprocess
import sys
import time

from . import __version__, doctor
from .engine import LEVELS, Engine
from .fsops import ManagerError, holds_files
from .home import Home
from .package import Package, find_packages, version_key
from .store import SITES, Report, addresses, host, site


def size(count: int) -> str:
    return "%.1f GB" % (count / 1024 ** 3) if count >= 1024 ** 3 else "%d MB" % -(-count // 1048576)


class Screen(Report):
    """一行进度，原地刷新。输出被重定向时只说开头和结尾。"""

    def __init__(self, quiet=False):
        self.live, self.quiet = sys.stdout.isatty(), quiet
        self.label, self.total, self.done, self.shown = "", 0, 0, 0.0

    def say(self, text):
        if not self.quiet:
            print(("\r" + " " * 70 + "\r" if self.live else "") + "  " + text, flush=True)

    def begin(self, label, total):
        self.label, self.total, self.done, self.shown = label, max(1, total), 0, 0.0
        if not self.quiet and not self.live:
            print("  %s（%s）" % (label, size(total)), flush=True)

    def tick(self, count):
        self.done += count
        if self.live and not self.quiet and time.monotonic() - self.shown > .2:
            self.shown = time.monotonic()
            print("\r  %s  %d%%  %s / %s   " % (self.label, min(100, 100 * self.done // self.total), size(self.done), size(self.total)), end="", flush=True)

    def connecting(self, where):
        """连不上的时候要等一阵，得说在等谁。"""
        if self.live and not self.quiet:
            print("\r  %s  正在连接 %s……%s" % (self.label, where, " " * 12), end="", flush=True)

    def end(self):
        if self.live and not self.quiet:
            print("\r  %s  完成%s" % (self.label, " " * 30), flush=True)


REGISTERED = {"managed": "已启用", "external": "用旧办法装的", "none": "没有启用", "broken": "登记文件损坏"}


def package_folders(home: Home) -> list[Path]:
    """找组件包的地方：解压出来的那个文件夹里的 packages，以及安装位置里的 packages。"""
    if custom := os.environ.get("RUYI_MANAGER_PACKAGES"):
        return [Path(custom)]
    return [Path(__file__).resolve().parents[2].parent / "packages", home.root / "packages"]


def offers(home: Home) -> list[tuple[dict, Path]]:
    """手头的包，同一个组件只留最新的。坏的说一声，不挡住别的。"""
    best: dict[str, tuple[dict, Path]] = {}
    seen = set()
    for path in find_packages(package_folders(home)):
        if path.resolve() in seen:
            continue
        seen.add(path.resolve())
        try:
            with Package(path) as package:
                m = package.manifest
        except ManagerError as exc:
            print("  跳过 %s：%s" % (path.name, exc))
            continue
        old = best.get(m["id"])
        if not old or version_key(m["version"]) >= version_key(old[0]["version"]):
            best[m["id"]] = (m, path)
    return [best[k] for k in sorted(best)]


def describe(m: dict) -> str:
    lines = ["%s %s" % (m["name"], m["version"]),
             "  占用空间：程序 %d MB，模型 %d MB" % (m["sizeMiB"]["program"], m["sizeMiB"]["models"]),
             "  需要内存：约 %d MB%s" % (m["hardware"]["memoryMiB"], {"none": "，不用显卡", "optional": "，有合适的显卡会更快", "required": "，必须有显卡"}[m["hardware"]["gpu"]]),
             "  需要如意：%s 或更新" % m["needs"]["workbench"],
             "  你的文字：%s" % ("会以明文存在这台电脑上，存放在组件自己的作品文件夹里" if m["storesText"] else "不存到磁盘"),
             "  交给它的内容：%s" % {False: "组件自己写明，不离开这台电脑", True: "组件自己写明，可能会离开这台电脑"}.get(m.get("sendsOut"), "没有写明会不会离开这台电脑"),
             "  许可："]
    names = {"code": "程序", "library": "运行库", "embedded": "内含的库", "weights": "模型"}
    lines += ["    %s · %s：%s" % (names[r["part"]], r["name"], r["licence"]) for r in m["licences"]]
    return "\n".join(lines)


def way(target: str) -> str:
    return "原来的安装" if target == "external" else " " + target.partition("~")[0]


def show_list(engine: Engine) -> list[dict]:
    rows = engine.list()
    if not rows:
        print("还没有装任何组件。")
    for number, r in enumerate(rows, 1):
        extra = ["等着删完"] if r["removing"] else []
        if r["back"]:
            extra.append("可以回到%s" % "或".join(way(x) for x in r["back"]))
        if r["workBytes"]:
            extra.append("作品 " + size(r["workBytes"]))
        print("  %d. %s  %s  %s%s" % (number, r["name"], r["version"] or "-", REGISTERED[r["registered"]], "（%s）" % "，".join(extra) if extra else ""))
    return rows


def show_doctor(report: dict) -> None:
    marks = {"passed": "正常", "failed": "有问题", "skipped": "跳过"}
    print("可用空间 %s" % size(report["freeMiB"] * 1048576))
    if report.get("privateFolder"):
        print("  有问题  管理器是从另一个应用里启动的，它装的东西如意看不见。请在文件资源管理器里双击启动。")
    for c in report["components"]:
        print("%s %s" % (c["id"], c["version"]))
        for r in c["checks"]:
            print("  %s  %s" % (marks[r["status"]] if r["code"] != "advice" else "能用", r["message"]))
    if not report["components"]:
        print("还没有装任何组件。")


def after_change(result: dict) -> None:
    if result.get("changed", True):
        print("\n完成。重新打开如意后生效。")
    else:
        print("\n已经是这个版本，检查过是完整的。")


def install(engine: Engine, path, network: bool, older: bool, optional=()) -> None:
    result = engine.install(path, network=network, older=older, optional=optional)
    for note in result["notes"]:
        print("  " + note)
    after_change(result)


# ── 自己留一份：压缩包解出来的文件夹被删掉以后，还能卸载和回退 ───────────

def settle(engine: Engine) -> None:
    from .settle import settle as work
    try:
        with engine.locked():
            work(engine)
    except (ManagerError, OSError, ValueError) as exc:
        print("  没能把管理器自己留一份（%s）。请保留现在这个文件夹，以后卸载和回退要用。" % exc)


# ── 菜单 ─────────────────────────────────────────────────────────────────

def ask(text: str) -> str:
    try:
        return input(text).strip()
    except EOFError:
        return ""


def yes(text: str) -> bool:
    return ask(text + "（输入 y 继续，直接按回车取消）：").lower() in ("y", "yes", "是")


def choose(rows: list, text: str):
    answer = ask(text)
    return rows[int(answer) - 1] if answer.isdigit() and 1 <= int(answer) <= len(rows) else None


def menu(engine: Engine) -> int:
    print("如意组件管理器 %s\n安装位置：%s\n" % (__version__, engine.home.root))
    try:
        with engine.locked():
            for note in engine.recover():
                print("  " + note)
    except (ManagerError, OSError) as exc:
        print(exc)
    while True:
        rows = []
        try:
            print("\n已装的组件：")
            rows = show_list(engine)
        except Exception as exc:  # noqa: BLE001 - 列不出来也要让用户能重新安装
            print("  列不出来（%s：%s）。可以选 1，用组件包重新安装来修复。" % (type(exc).__name__, exc))
        print("\n  1 安装或更新    2 体检    3 回退    4 卸载    5 清理下载缓存    0 退出")
        answer = ask("要做什么？输入数字后按回车：")
        try:
            if answer in ("0", ""):
                return 0
            if answer == "1":
                menu_install(engine)
            elif answer == "2":
                print("\n正在体检，每个组件会试着启动一次，可能要几十秒……")
                show_doctor(doctor.report(engine.home))
            elif answer == "3":
                able = [(r, target) for r in rows for target in r["back"]]
                if not able:
                    print("没有可以回退的组件。")
                    continue
                for number, (r, target) in enumerate(able, 1):
                    print("  %d. %s：现在%s，回到%s" % (number, r["name"], " " + r["version"] if r["version"] else "没有启用", way(target)))
                if picked := choose(able, "选哪一个？"):
                    engine.rollback(picked[0]["id"], picked[1])
                    after_change({})
            elif answer == "4":
                menu_uninstall(engine, rows)
            elif answer == "5":
                print("会删掉没下完的下载，也会删掉下载缓存里已经下好的模型文件。已安装的组件不受影响，"
                      "但以后重装这些组件或补装模型时可能要重新下载。")
                with engine.locked():
                    for note in engine.recover():
                        print("  " + note)
                    gone = engine.clean()
                show_cleanup(engine, gone)
        except ManagerError as exc:
            print("\n没有做成：%s" % exc)
        except OSError as exc:
            print("\n没有做成，Windows 报告：%s" % exc)
        except Exception as exc:  # noqa: BLE001 - 一处没料到的错不能把窗口关掉
            print("\n没有做成，管理器自己出了错（%s：%s）。原来能用的组件不受影响。" % (type(exc).__name__, exc))


def menu_install(engine: Engine) -> None:
    rows = offers(engine.home)
    installed = {r["id"]: r for r in engine.list()}
    print("\n可以安装的组件：" if rows else "\n这里没有组件包：%s\n把组件包放进去再选一次，或者直接把它拖进这个窗口。" % package_folders(engine.home)[-1])
    for number, (m, _path) in enumerate(rows, 1):
        now = installed.get(m["id"])
        note = "" if not now or now["registered"] == "none" else "（现在是 %s，%s）" % (now["version"], REGISTERED[now["registered"]])
        print("  %d. %s %s%s" % (number, m["name"], m["version"], note))
    answer = ask("安装哪一个？输入数字，或把组件包拖进这个窗口后按回车：")
    if answer.isdigit() and 1 <= int(answer) <= len(rows):
        path = rows[int(answer) - 1][1]
    elif answer.strip('"& \''):
        path = Path(answer.strip('"& \''))
    else:
        return
    with Package(path) as package:
        m = package.manifest
    engine.can_run(path)
    print("\n" + describe(m) + "\n")
    if (installed.get(m["id"]) or {}).get("registered") == "external":
        print("这台电脑上已经有用旧办法装的一份。它的文件不会动；只要它还在原处，就可以回退到它。\n模型和它的一模一样时直接沿用，不用重新下载。\n")
    if not yes("安装它吗？"):
        return
    network, optional = False, []
    print("正在核对手边的模型……", flush=True)
    missing = engine.missing_models(path)
    needed = [model for model in missing if not model["optional"]]
    if needed:
        network = yes("这台电脑上没有必需的模型%s，或者已经损坏。要不要联网下载（一共 %s）？" % ("".join("「%s」" % model["name"] for model in needed), size(sum(model["bytes"] for model in needed))))
        if not network:
            print("没有安装。也可以换带模型的离线包。")
            return
    for model in missing:
        if model["optional"]:
            if yes("可选的模型「%s」这台电脑上没有完好的一份。要不要联网下载（%s）？" % (model["name"], size(model["bytes"]))):
                optional.append(model["id"])
    if (network or optional) and not engine.home.source:
        first = host(addresses(engine.home, ["https://%s/" % s for s in SITES])[0])   # 原站；或 HF_ENDPOINT 里写的；原站刚才没有回应的话，是镜像
        other = "modelscope.cn" if first != "modelscope.cn" else "huggingface.co"
        called = {"huggingface.co": "原站 huggingface.co", "modelscope.cn": "国内的魔搭 modelscope.cn", "hf-mirror.com": "镜像 hf-mirror.com"}
        if ask("从哪里下载？直接按回车：" + called.get(first, first) + "。输入 2：" + called[other] + "。\n哪一个没有回应都会自动换另一个；下好的文件都要和清单核对，对不上的不用：") == "2":
            engine.home.source = other
            engine.home.silent.discard(other)   # 他点名要去的，先去
    install(engine, path, network, False, optional)


def show_cleanup(engine, gone):
    print("已清理 %d 字节 / Removed %d bytes" % (gone, gone))
    if engine.pending:
        print("仍有文件，未清理 / Files remain: %s" % engine.pending)


def menu_uninstall(engine: Engine, rows: list) -> None:
    picked = choose(rows, "卸载哪一个？")
    if not picked:
        return
    print("\n%s 要怎样卸载？\n  1 只停用：如意不再启动它，文件都留着，以后可以用「回退」恢复\n  2 删除程序和它的模型，保留你的作品\n  3 删除程序，并把你的作品放进回收站" % picked["name"])
    if picked["registered"] == "external":
        print("这一份是用旧办法装的，它自己的文件夹不归管理器管，哪一种都不会删它。")
    level = {"1": "registration", "2": "program", "3": "all"}.get(ask("输入数字："))
    if not level:
        return
    if level == "all" and not holds_files(engine.home.work(picked["id"])):
        level = "program"
    if level == "all":
        print("作品目录 / Work folder: %s" % engine.home.work(picked["id"]))
        if ask("确定要把作品也放进回收站吗？请输入「删除作品」四个字：") != "删除作品":
            print("没有删除任何东西。")
            return
    elif not yes("请先关掉如意。继续吗？"):
        return
    result = engine.uninstall(picked["id"], level)
    print("\n已卸载。" + (result["workProblem"] or ("你的作品还在：%s（%s）" % (result["work"], size(result["workKeptBytes"])) if result["work"] else "")))
    if result["old"]:
        print("管理器来之前的那份安装没有动：%s" % result["old"])


# ── 命令 ─────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():   # 输出到文件或别的程序时统一用 UTF-8
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(prog="组件管理器", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="安装位置。第一次安装时指定一次，以后会记住")
    sub = ap.add_subparsers(dest="command")
    p = sub.add_parser("list")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("install")
    p.add_argument("package")
    p.add_argument("--online", action="store_true", help="缺必需的模型时从原站下载")
    p.add_argument("--from", dest="source", default="", metavar="网站", help="先从这里下载模型：modelscope.cn、hf-mirror.com，或另一个 Hugging Face 镜像的 https:// 地址")
    p.add_argument("--with", dest="optional", action="append", default=[], metavar="模型编号", help="缺这个可选模型时也下载，可以写几次")
    p.add_argument("--older", action="store_true", help="允许装比现在更旧的版本")
    p = sub.add_parser("update")
    p.add_argument("id", nargs="?")
    p.add_argument("--online", action="store_true")
    p.add_argument("--from", dest="source", default="", metavar="网站", help="同上")
    p = sub.add_parser("doctor")
    p.add_argument("id", nargs="?")
    p.add_argument("--json", action="store_true")
    p.add_argument("--deep", action="store_true", help="重算每个文件的摘要，较慢")
    p = sub.add_parser("rollback")
    p.add_argument("id")
    p.add_argument("--to", help="版本号，或 external（管理器来之前的那份安装）。不写就是上一版")
    p = sub.add_parser("uninstall")
    p.add_argument("id")
    p.add_argument("--level", choices=LEVELS, required=True)
    p.add_argument("--yes", action="store_true", help="不再确认；level=all 时必须给")
    sub.add_parser("clean")
    args = ap.parse_args(argv)
    home = Home(args.root)
    engine = Engine(home, Screen(quiet=getattr(args, "json", False)))
    try:
        if getattr(args, "source", ""):
            home.source = site(args.source)
        if args.command is None:
            home.claim()
            if real := home.hidden():
                print("管理器是从另一个应用里启动的，Windows 会把文件放到只有那个应用看得见的地方：\n  %s\n请在文件资源管理器里双击「组件管理器.cmd」。" % real)
                return 1
            settle(engine)
            return menu(engine)
        if args.command == "list":
            print(json.dumps(engine.list(), ensure_ascii=False, indent=2)) if args.json else show_list(engine)
        elif args.command == "install":
            install(engine, args.package, args.online, args.older, args.optional)
        elif args.command == "update":
            return update(engine, args.id, args.online)
        elif args.command == "doctor":
            if args.id and args.id not in home.components():
                raise ManagerError("not_installed", "没有装这个组件：%s" % args.id)
            report = doctor.report(home, args.id, args.deep)
            print(json.dumps(report, ensure_ascii=False, indent=2)) if args.json else show_doctor(report)
            return 0 if report["ok"] else 2
        elif args.command == "rollback":
            engine.rollback(args.id, args.to)
            after_change({})
        elif args.command == "uninstall":
            if args.level == "all" and not args.yes:
                raise ManagerError("not_confirmed", "这会把作品放进回收站。确定的话加上 --yes。")
            result = engine.uninstall(args.id, args.level)
            print(json.dumps(result, ensure_ascii=False))
            return 1 if result["workProblem"] else 0
        elif args.command == "clean":
            if home.owned():
                with engine.claimed():
                    for note in engine.recover():
                        print(note)
                    show_cleanup(engine, engine.clean())
                    if engine.pending:
                        return 1
            else:
                print("没有可以清理的。")
        return 0
    except ManagerError as exc:
        print("没有做成（%s）：%s" % (exc.code, exc), file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError) as exc:
        print("没有做成，Windows 报告：%s" % exc, file=sys.stderr)
        return 1


def update(engine: Engine, only: str | None, network: bool) -> int:
    installed = {r["id"]: r for r in engine.list()}
    if only and only not in installed:
        raise ManagerError("not_installed", "没有装这个组件：%s" % only)
    newer = [(m, path) for m, path in offers(engine.home) if m["id"] in installed and (not only or m["id"] == only) and installed[m["id"]]["registered"] == "managed"
             and version_key(m["version"]) > version_key(installed[m["id"]]["version"])]
    if not newer:
        print("没有更新的包。把新的组件包放进 %s 再试。" % package_folders(engine.home)[-1])
    for m, path in newer:
        print("%s：%s → %s" % (m["name"], installed[m["id"]]["version"], m["version"]))
        install(engine, path, network, False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
