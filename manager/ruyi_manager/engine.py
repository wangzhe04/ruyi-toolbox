"""安装、更新、回退、卸载。每一步都可以被打断：登记文件始终指着一个能用的版本，或者没有登记。

安装的顺序：在临时位置备齐 Python、模型、程序和依赖，逐个核对 → 改名到版本文件夹 → 在最终位置体检 → 切换登记 → 清掉更旧的版本。
体检没过就删掉新的，登记一个字都不动。上一版总是留着，它要用的东西都在它自己的文件夹里。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import contextlib

from . import adopt, cleanup, doctor, store
from .fsops import (PATH_MAX, ManagerError, copy_checked, digest, exclusive, free_bytes, holds_files, link_or_copy, long, patient, read_json,
                    plain, require_plain, remove_tree, step, to_recycle_bin, tree_bytes, write_json)
from .home import Home
from .package import CONTRACT, Package, version_key
from .store import Report

LEVELS = ("registration", "program", "all")


def _same_size(path: Path, size: int) -> bool:
    try:
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


def _same_bytes(path: Path, size: int, sha: str) -> bool:
    try:
        return path.stat().st_size == size and digest(path) == sha
    except OSError:
        return False


class Engine:
    def __init__(self, home: Home | None = None, report: Report | None = None, *, recycle=to_recycle_bin):
        self.home = home or Home()
        self.report = report or Report()
        self.recycle = recycle
        self._staging_pending = self._downloads_pending = ""
        self.known: dict = {}   # 刚核对过的模型文件，见 store.find

    def locked(self):
        return exclusive(self.home.lock)

    @property
    def pending(self) -> str:
        return ", ".join(filter(None, (self._staging_pending, self._downloads_pending)))

    # ── 收拾上次没做完的事 ──────────────────────────────────────────────

    def recover(self) -> list[str]:
        """调用方已拿着锁。回做了什么，给用户看。收拾不了的留到下次，绝不因此挡住别的事。"""
        home, notes = self.home, []
        self._staging_pending = ""
        if not home.owned():
            return notes
        for cid in home.components():
            try:
                self._recover(cid, notes)
            except ManagerError as exc:
                notes.append("%s：%s" % (cid, exc))
            except OSError as exc:
                notes.append("%s：上次没做完的事这次也没能收拾好（%s），下次再试。" % (cid, exc.strerror or exc))
        if not self._empty_staging():
            self._staging_pending = str(home.staging)
            notes.append("临时文件尚未清理 / Cleanup pending: %s" % home.staging)
        return notes

    def _recover(self, cid: str, notes: list[str]) -> None:
        require_plain(self.home.component(cid) / "state.json")
        home, state = self.home, self.home.state(cid)
        if isinstance(state.get("next"), dict):
            home.finish_switch(cid)
            notes.append("%s：上次切换版本时被打断，已核对清楚。" % cid)
        if state.get("removing") in LEVELS:
            # 作品只在用户刚刚确认过的那一次才动。隔了一阵子再接着做，里面可能已经有新东西
            done = self._remove(cid, "program" if state["removing"] == "all" else state["removing"], again=True)
            kept = "你的作品没有动：%s" % done["work"] if done["work"] else ""
            notes.append("%s：%s" % (cid, done["workProblem"] or "上次卸载没有做完，已继续完成。" + kept))
            return
        now = home.current(cid)
        for folder in home.folders(cid):
            if not home.ready(cid, folder) and now != ("managed", folder):   # 如意正指着的那个，再怎么不对也不在这里删
                if self._discard(home.component(cid) / folder):
                    notes.append("%s：清掉了没有装完的 %s。" % (cid, folder))
                else:
                    notes.append("未清理 / Kept: %s" % (home.component(cid) / folder))
        self.prune(cid)
        store.remove_file(home.records / (".%s.json.ruyi-manager.tmp" % cid))

    def _empty_staging(self) -> bool:
        folder = self.home.staging
        if not plain(folder):
            return False
        try:
            if folder.is_dir():
                for row in folder.iterdir():
                    try:
                        if not (row.name.isascii() and row.name.isdigit() and plain(row) and row.is_dir()):
                            continue
                        if cleanup.discard_stage(row):
                            continue
                        rows = list(row.iterdir())
                        # 只有标记的草稿或半截标记（或空文件夹）才直接收；有别的内容一律保留
                        if all(p.name in (cleanup.MARKER, cleanup.DRAFT) and plain(p) and p.is_file() for p in rows):
                            for p in rows:
                                store.remove_file(p)
                            with contextlib.suppress(OSError):
                                row.rmdir()
                    except OSError:
                        continue
                return not any(folder.iterdir())
            return not folder.exists()
        except OSError:
            return False

    def _discard(self, folder: Path) -> bool:
        """先改名挪开再删：删到一半断电，剩下的也只是临时位置里的垃圾。被占用就先留着。"""
        if not plain(folder):
            return False
        if not os.path.lexists(long(folder)):
            return True
        names = cleanup.checked(folder, legacy=True, manager=folder.parent == self.home.root / "manager")
        if names is None:
            return False
        aside = self.home.scratch()
        try:
            if cleanup.MARKER not in names:
                cleanup.mark(folder, names)
                names.append(cleanup.MARKER)
            os.rename(long(folder), long(aside))
        except (OSError, ManagerError):
            return False
        step("discard:moved")
        if not remove_tree(aside, names):
            return False
        step("discard:gone")
        return True

    # ── 安装与更新 ─────────────────────────────────────────────────────

    def can_run(self, path) -> None:
        """运行库不在包里的组件（显卡版语音识别），这台电脑上有没有能沿用的。没有就报错：要在问「下不下载模型」之前说。"""
        with Package(path) as package:
            self._runtime(package.manifest["id"], package.manifest)

    def missing_models(self, path) -> list[dict]:
        """不联网凑不齐的模型：[{id, name, bytes, optional}]。界面用它来问要不要下载。坏了的也算没有。"""
        self.known.clear()
        with Package(path) as package:
            return [{"id": x["id"], "name": x["name"], "bytes": sum(v[0] for v in x["files"].values()), "optional": bool(x.get("optional"))}
                    for x in package.manifest.get("models", []) if not store.at_hand(self.home, package.manifest["id"], package, x, self.known)]

    def install(self, path, *, network: bool = False, optional=(), older: bool = False) -> dict:
        """装一个包并切换过去。同一个版本再装一次等于修复。

        network：必需的模型缺了就下载。optional：缺了也要下载的可选模型的编号；没列出的可选模型，手边有就用，没有就算了。"""
        with Package(path) as package, self.claimed():
            m, home = package.manifest, self.home
            cid = m["id"]
            require_plain(home.component(cid))
            require_plain(home.record(cid))
            self._compatible(m)
            if home.state(cid).get("removing"):   # 卸到一半又想装回来：以这一次为准，别先接着卸
                home.save_state(cid, {**home.state(cid), "removing": None, "unregistered": None}, "state.kept")
            notes = self.recover()
            how, now = home.current(cid)
            base = now if how == "managed" else home.previous(cid)
            if base and not older and version_key(m["version"]) < version_key(base):
                raise ManagerError("older_version", "已经装着 %s，这个包是更旧的 %s。要用旧版请选「回退」。" % (base.partition("~")[0], m["version"]))
            wanted = {x["id"] for x in m.get("models", []) if not x.get("optional")} if network else set()
            wanted |= set(optional)
            broken, reusable = set(), []
            for folder in home.folders(cid):   # 这个包已经装好了，只差切换，或者什么都不差
                if not self._same(cid, folder, package):
                    continue
                active = (how, now) == ("managed", folder)
                if doctor.folder_problems(home, cid, folder, deep=active):
                    broken.add(folder)
                else:
                    reusable.append(folder)
                    # 补模型也走整版切换。体检失败或被打断时，原目录仍和登记一致。
                    if self._adding_models(cid, folder, package, wanted):
                        continue
                    if not active and self._optional_problem(cid, folder, m):
                        broken.add(folder)
                        continue
                    self._check(cid, folder, "这一版")
                    changed = not home.as_registered(cid, folder)
                    if changed:
                        home.switch(cid, folder, broken)
                    self._settled(cid, m)
                    return {"id": cid, "version": m["version"], "folder": folder, "changed": changed, "notes": notes}
            table, packages = self._runtime(cid, m)
            source = next((folder for folder in reusable if folder not in broken), None)
            self._room(package, table, wanted, source)
            folder = self._new_folder(cid, m["version"])
            python = None
            if not os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
                python = next((listing for _, listing in store.python_sources(home, m["python"])), None)
            names = cleanup.inventory(package.files, m.get("models", []), table, python)
            metadata = ["component.json", "files.json", "lib.json", "ready.json"]
            names.extend(metadata)
            names.extend(str(Path(n).with_name(".%s.ruyi-manager.tmp" % Path(n).name)).replace(os.sep, "/")
                         for n in metadata + ["python/python.json"])
            stage = cleanup.stage(home, names)
            step("stage")
            try:
                for model in m.get("models", []):   # 最容易出错的放在最前面
                    if not store.put_model(home, cid, package, model, stage / "models" / model["id"], model["id"] in wanted, self.report, self.known):
                        remove_tree(stage / "models" / model["id"], model["files"])
                        self.report.say("没有装可选的模型「%s」。以后想要，再装一次同一个包。" % model["name"])
                if not os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
                    store.put_python(home, m["python"], stage / "python", self.report)
                self._unpack(package, stage, table, packages, source)
                home.registration(m, folder, stage)   # 登记写不出来，就不必放到位了
            except BaseException:
                cleanup.discard_stage(stage)
                raise
            step("before:version")
            os.makedirs(long(home.component(cid)), exist_ok=True)
            patient(os.rename, long(stage), long(home.component(cid) / folder))
            step("placed:version")
            if m["register"].get("hyperlink"):
                os.makedirs(long(home.work(cid)), exist_ok=True)
            try:
                self._check(cid, folder, "新版本")
            except ManagerError:
                self._discard(home.component(cid) / folder)
                raise
            write_json(home.component(cid) / folder / "ready.json", {"schema": 1, "fingerprint": package.fingerprint}, "ready.json")
            if base and base not in broken and doctor.folder_problems(home, cid, base, deep=False):   # 停用着的那一版也要看
                broken.add(base)
            home.switch(cid, folder, broken)   # 修复：坏掉的那份不当上一版
            self._settled(cid, m)
            return {"id": cid, "version": m["version"], "folder": folder, "changed": True, "notes": notes}

    def claimed(self):
        """确认这个位置能用、归我们，再拿锁。"""
        home = self.home
        home.claim()
        if real := home.hidden():
            raise ManagerError("private_folder", "管理器是从另一个应用里启动的，Windows 会把文件放到只有那个应用看得见的地方：%s\n"
                               "请在文件资源管理器里双击「组件管理器.cmd」。" % real)
        return self.locked()

    def _settled(self, cid: str, m: dict) -> None:
        self.known.clear()
        self.prune(cid)
        for model in m.get("models", []):
            store.forget_downloads(self.home, model)

    def _compatible(self, m: dict) -> None:
        low, high = m["needs"]["contract"]
        if not low <= CONTRACT <= high:
            raise ManagerError("contract", "这个组件要用第 %d 版连接约定，管理器只认第 %d 版。请先更新%s。"
                               % (low if CONTRACT < low else high, CONTRACT, "组件管理器和如意" if CONTRACT < low else "这个组件"))

    def _same(self, cid: str, folder: str, package: Package) -> bool:
        try:
            return (read_json(self.home.component(cid) / folder / "ready.json") or {}).get("fingerprint") == package.fingerprint
        except (ValueError, AttributeError, OSError):
            return False

    def _new_folder(self, cid: str, version: str) -> str:
        taken, number = set(self.home.folders(cid)), 1
        while (name := version if number == 1 else "%s~%d" % (version, number)) in taken:
            number += 1
        return name

    def _adding_models(self, cid: str, folder: str, package: Package, wanted: set) -> bool:
        for model in package.manifest.get("models", []):
            target = self.home.component(cid) / folder / "models" / model["id"]
            require_plain(target)
            if not target.is_dir() and (model["id"] in wanted and model["urls"]
                                        or store.at_hand(self.home, cid, package, model, self.known)):
                return True
        return False

    def _runtime(self, cid: str, m: dict):
        """要沿用的运行库：({相对名: [[可能的来源…], 字节数, SHA-256]}, 包清单)。先看管理器自己装的，再看旧安装；一处的文件坏了就用另一处的。"""
        rules = m.get("adopt")
        if not rules:
            return {}, []
        home = self.home
        how, now = home.current(cid)
        table, packages, reason = {}, [], None
        for folder in dict.fromkeys([now] * (how == "managed") + home.folders(cid)):
            base = home.component(cid) / folder
            try:
                kept = read_json(base / "lib.json")
                same = home.manifest(cid, folder)["python"] == m["python"]
                have = {adopt.norm(p["name"]): p["version"] for p in kept["packages"]}
                files = kept["files"]
            except (ValueError, TypeError, KeyError, OSError, ManagerError):
                continue
            if not same or any(adopt.numbers(have.get(adopt.norm(n), "0")) < adopt.numbers(v) for n, v in rules["needs"].items()):
                continue
            if not table:
                table, packages = {n: [[base / "lib" / n], *row] for n, row in files.items()}, kept["packages"]
            else:
                for name, row in files.items():
                    if name in table and table[name][1:] == row:
                        table[name][0].append(base / "lib" / name)
        record = home.old_record(cid)
        site = adopt.site_of(record) if record else None
        if site is not None:
            self.report.say("正在核对旧安装里的运行库……")
            try:
                found, listed = adopt.survey(site, rules["needs"], m["python"], adopt.python_of(record))
                if not table:
                    packages = listed
                    table = {n: [[site / n], *row] for n, row in found.items()}
                else:
                    for name, row in found.items():
                        if name in table and table[name][1:] == row:
                            table[name][0].append(site / name)
            except ManagerError as exc:
                reason = exc
        if not table:
            raise reason or ManagerError("runtime_missing", "「%s」要用显卡运行库，它有好几 GB，不在包里。请先按组件自己的说明装一次，再用管理器接管。" % m["name"])
        return table, packages

    def _room(self, package: Package, table: dict, wanted: set, source: str | None = None) -> None:
        """路径放得下吗，磁盘放得下吗。硬链接不占空间，只算真要复制和下载的。"""
        home, m = self.home, package.manifest
        final = home.component(m["id"]) / (m["version"] + "~99")
        names = [*package.files, *("lib/" + n for n in table), *("models/%s/%s" % (x["id"], n) for x in m.get("models", []) for n in x["files"])]
        length = len(str(final)) + 1 + max(map(len, names))
        if os.name == "nt" and length > PATH_MAX:
            raise ManagerError("path_too_long", "安装位置的路径太长，Windows 会找不到里面的文件（最长 %d 个字符，上限 %d）：%s\n请换一个更短的位置，例如 D:\\RuyiToolbox。"
                               % (length, PATH_MAX, home.root))
        away = lambda path: path.drive.lower() != home.root.drive.lower()  # noqa: E731
        base = home.component(m["id"]) / source if source else None
        need = 100 * 1048576 + sum(size for name, (size, _sha) in package.files.items() if base is None or not _same_size(base / name, size))
        for model in m.get("models", []):
            for name, (size, _sha) in model["files"].items():
                found = store.near(home, m["id"], model, name)
                if package.has("models/%s/%s" % (model["id"], name)) or found and away(found[0]) or not found and model["id"] in wanted:
                    need += size
        need += sum(row[1] for row in table.values() if away(row[0][0]))
        if free_bytes(home.root) < need:
            raise ManagerError("disk_full", "磁盘空间不够：还需要约 %d MB，%s 上只剩 %d MB。" % (need // 1048576, home.root.anchor, free_bytes(home.root) // 1048576))

    def _unpack(self, package: Package, stage: Path, table: dict, packages: list, source: str | None = None) -> None:
        report = self.report
        report.begin("解压并核对 " + package.manifest["name"], sum(v[0] for v in package.files.values()) + sum(v[1] for v in table.values()))
        base = self.home.component(package.manifest["id"]) / source if source else None
        for name, (size, sha) in package.files.items():
            if base is not None and _same_bytes(base / name, size, sha):
                link_or_copy(base / name, stage / name, size, sha, report.tick)
            else:
                with package.open(name) as fh:
                    copy_checked(fh, stage / name, size, sha, report.tick, name)
            step("unpack:file")
        if table:
            self._take_over(table, stage / "lib")
            step("unpack:runtime")
            write_json(stage / "lib.json", {"schema": 1, "packages": packages, "files": {n: row[1:] for n, row in table.items()}}, "lib.json")
        write_json(stage / "files.json", package.files, "files.json")
        write_json(stage / "component.json", package.manifest, "component.json")
        report.end()

    def _take_over(self, table: dict, target: Path) -> None:
        """核对运行库的每个文件，再用硬链接放过来。显卡版有两万多个文件，分四路做。"""
        for folder in {target / Path(name).parent for name in table}:
            os.makedirs(long(folder), exist_ok=True)

        def one(item):
            name, (sources, size, sha) = item
            for source in sources:
                try:
                    if digest(source) == sha:
                        link_or_copy(source, target / name, size, sha)
                        return size
                except FileNotFoundError:
                    continue
            raise ManagerError("file_damaged", "旧安装里的 %s 和它自己的清单不一致，运行库不能沿用。" % name)
        with ThreadPoolExecutor(4) as pool:
            try:
                for size in pool.map(one, table.items()):
                    self.report.tick(size)
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise

    def _optional_problem(self, cid: str, folder: str, manifest: dict) -> str:
        """启动体检用不到可选模型。启用备用安装前按清单里的摘要核对。"""
        base = self.home.component(cid) / folder
        try:
            for model in manifest.get("models", []):
                if model.get("optional") and (errors := doctor.model_problems(base, model, deep=True)):
                    return errors[0]
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            return "%s 的模型清单损坏" % folder
        return ""

    def _check(self, cid: str, folder: str, what: str) -> None:
        self.report.say("正在体检，会试着启动它一次……")
        step("before:doctor")
        rows = doctor.examine(self.home, cid, folder, deep=False)
        step("after:doctor")
        failed = [r for r in rows if r["status"] == "failed"]
        if failed:
            raise ManagerError("doctor_failed", "%s没有通过体检，没有启用它：\n" % what + "\n".join("  - " + r["message"] for r in failed))
        for r in rows:
            if r["code"] == "advice":   # 能用，但组件有话要说，例如没有显卡会很慢
                self.report.say(r["message"])

    def prune(self, cid: str) -> None:
        """只留现在用的和上一版。文件被占用就先留着，下次再清。

        停用着、登记读不懂、上一版的记录坏了，或者用户又把旧安装登记回来了：都分不清哪一版还要用，一个都不动。"""
        home = self.home
        how, now = home.current(cid)
        if how != "managed" or home.state(cid).get("damaged"):
            return
        for folder in home.folders(cid):
            if folder not in (now, home.previous(cid)):
                if not self._discard(home.component(cid) / folder):
                    self.report.say("旧版本尚未清理 / Cleanup pending: %s" % (home.component(cid) / folder))

    # ── 回退 ───────────────────────────────────────────────────────────

    def rollback(self, cid: str, target: str | None = None) -> dict:
        """缺省回到上一版；target="external" 回到管理器来之前的那份安装。"""
        if cid not in self.home.components():
            raise ManagerError("not_installed", "没有装这个组件：%s" % cid)
        with self.claimed():
            self.recover()
            ways = self.home.ways_back(cid)
            if not ways or target is not None and target not in ways:
                raise ManagerError("no_previous", "没有可以回退的版本。原来的那份安装如果被移动或删除了，也回不去。")
            target = target or ways[0]
            if target != "external":
                if problem := self._optional_problem(cid, target, self.home.manifest(cid, target)):
                    raise ManagerError("doctor_failed", "上一版没有通过体检，没有启用它：%s" % problem)
                self._check(cid, target, "上一版")
            self.home.switch(cid, target)
            return {"id": cid, "folder": target}

    # ── 卸载 ───────────────────────────────────────────────────────────

    def uninstall(self, cid: str, level: str) -> dict:
        """registration 只撤登记；program 再删程序；all 再把作品放进回收站。作品放不进回收站就留着，回的 workProblem 里写明原因。"""
        if level not in LEVELS:
            raise ManagerError("bad_level", "卸载方式只能是 %s" % "、".join(LEVELS))
        home = self.home
        if cid not in home.components():
            raise ManagerError("not_installed", "没有装这个组件：%s" % cid)
        require_plain(home.record(cid))  # 拒绝的操作不能留下待恢复的卸载。
        with self.claimed():
            self.recover()
            how, now = home.current(cid)
            # 停用以后「回退」要能把它放回来，所以先记下再撤。上一版另外记着，不受影响
            state = {**home.state(cid), "unregistered": None, "off": now if how == "managed" else home.previous(cid)}
            if how == "external":   # 旧办法装的：只撤登记，程序在用户自己的目录里，不归我们删
                write_json(home.before(cid), now, "before.json")
            home.save_state(cid, {**state, "removing": level}, "state.removing")
            return self._remove(cid, level)

    def _remove(self, cid: str, level: str, again: bool = False) -> dict:
        """again：接着做上次没做完的。登记已经撤过，或者现在这份是用户后来自己放回来的，就不再碰它。"""
        home, base, work, problem = self.home, self.home.component(cid), self.home.work(cid), ""
        state = home.state(cid)
        require_plain(base / "state.json")
        if not state.get("unregistered"):
            if not again or not self._put_back_by_user(cid):
                home.forget(cid)
            home.save_state(cid, {**state, **({"removing": None} if level == "registration" else {"unregistered": True})}, "state.unregistered")
        if level == "all" and holds_files(work):
            step("before:recycle")
            try:
                require_plain(work)
                try:
                    tree_bytes(work, strict=True)
                except OSError:
                    raise ManagerError("unsafe_path", "作品无法安全检查，已保留 / Work kept: %s" % work) from None
                self.recycle(work)
            except ManagerError as exc:
                problem = str(exc)
            step("after:recycle")
        if level != "registration":
            pending = [f for f in home.folders(cid) if not self._discard(base / f)]
            if pending:
                raise ManagerError("in_use", "部分文件正在使用或归属不明，已保留。 / Files in use or unrecognized were kept. %s %s" % (base, problem))
        kept = holds_files(work)
        if level != "registration":
            require_plain(base)
            store.remove_file(base / "state.json")
            with contextlib.suppress(OSError):
                base.rmdir()
            if base.exists():
                problem += "已保留额外文件 / Extra files kept: %s" % base
            step("removed:component")
        return {"id": cid, "level": level, "workKeptBytes": tree_bytes(work) if kept else 0, "work": str(work) if kept else "", "workProblem": problem,
                "old": str((home.old_record(cid) or {}).get("run", {}).get("cwd") or "")}

    def _put_back_by_user(self, cid: str) -> bool:
        how, now = self.home.current(cid)
        try:
            return how == "external" and read_json(self.home.before(cid)) != now
        except (ValueError, OSError):
            return how == "external"

    def clean(self) -> int:
        """删掉没下完的下载，也删掉下载缓存里已下好的文件；已安装的组件保留自己的副本。回腾出了多少字节。调用方已拿着锁。"""
        self._downloads_pending = ""
        folder = self.home.downloads
        if not self.home.owned():
            return 0
        if not plain(folder):
            self._downloads_pending = str(folder)
            return 0
        if not folder.is_dir():
            if folder.exists():
                self._downloads_pending = str(folder)
            return 0
        size = 0
        for marker in folder.glob(".*.ruyi-download"):
            size += store.clear_download(self.home, marker.name[1:-len(".ruyi-download")])
        size += store.clear_legacy_downloads(self.home)
        with contextlib.suppress(OSError):
            folder.rmdir()
        if folder.exists():
            self._downloads_pending = str(folder)
        return size

    # ── 看 ─────────────────────────────────────────────────────────────

    def list(self) -> list[dict]:
        """哪里坏了也要列得出来，不然用户没法修。"""
        out, home = [], self.home
        for cid in home.components():
            how, now = home.current(cid)
            folders = [f for f in home.folders(cid) if home.ready(cid, f)]
            name = str(now.get("name") or cid)[:80] if how == "external" else cid
            for folder in ([now] if how == "managed" else []) + folders[::-1]:
                try:
                    name = home.manifest(cid, folder)["name"]
                    break
                except ManagerError:
                    continue
            version = now.partition("~")[0] if how == "managed" else str(now.get("version") or "") if how == "external" else ""
            out.append({"id": cid, "name": name, "registered": how, "version": version, "installed": folders, "back": home.ways_back(cid),
                        "removing": bool(home.state(cid).get("removing")), "workBytes": tree_bytes(home.work(cid)) if plain(home.work(cid)) and home.work(cid).is_dir() else 0})
        return out
