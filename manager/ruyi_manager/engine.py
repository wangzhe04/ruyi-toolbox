"""安装、更新、回退、卸载。每一步都可以被打断：登记文件始终指着一个能用的版本，或者没有登记。

安装的顺序：备 Python → 备模型 → 解压到临时位置并逐个核对 → 改名到版本文件夹 → 在最终位置体检 → 切换登记 → 清掉更旧的版本。
体检没过就删掉新的，登记一个字都不动。上一版总是留着。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path

from . import adopt, doctor, store
from .fsops import (PATH_MAX, ManagerError, copy_checked, digest, exclusive, free_bytes, link_or_copy, long, private_copy, read_json,
                    remove_tree, step, to_recycle_bin, tree_bytes, write_json)
from .home import Home
from .package import CONTRACT, Package, version_key
from .store import Report, place

LEVELS = ("registration", "program", "all")


class Engine:
    def __init__(self, home: Home | None = None, report: Report | None = None, *, recycle=to_recycle_bin):
        self.home = home or Home()
        self.report = report or Report()
        self.recycle = recycle

    def locked(self):
        return exclusive(self.home.lock)

    # ── 收拾上次没做完的事 ──────────────────────────────────────────────

    def recover(self) -> list[str]:
        """调用方已拿着锁。回做了什么，给用户看。"""
        home, notes = self.home, []
        for cid in home.components():
            state = home.state(cid)
            if isinstance(state.get("next"), dict):
                home.finish_switch(cid)
                notes.append("%s：上次切换版本时被打断，已核对清楚。" % cid)
            if state.get("removing") in LEVELS:
                self._remove(cid, state["removing"])
                notes.append("%s：上次卸载没有做完，已继续完成。" % cid)
                continue
            for folder in home.folders(cid):
                if not home.ready(cid, folder):
                    self._discard(home.component(cid) / folder)
                    notes.append("%s：清掉了没有装完的 %s。" % (cid, folder))
            self.prune(cid)
            draft = home.records / (".%s.json.ruyi-manager.tmp" % cid)
            if draft.exists():
                draft.unlink()
        self._empty_staging()
        return notes

    def _empty_staging(self) -> None:
        if self.home.staging.is_dir():
            for row in list(self.home.staging.iterdir()):
                remove_tree(row) if row.is_dir() else store.remove_file(row)

    def _discard(self, folder: Path) -> bool:
        """先改名挪开再删：删到一半断电，剩下的也只是临时位置里的垃圾。被占用就先留着。"""
        if not os.path.lexists(long(folder)):
            return True
        aside = self.home.scratch()
        try:
            os.rename(long(folder), long(aside))
        except OSError:
            return False
        step("discard:moved")
        remove_tree(aside)
        step("discard:gone")
        return True

    # ── 安装与更新 ─────────────────────────────────────────────────────

    def install(self, path, *, network: bool = False, older: bool = False) -> dict:
        """装一个包并切换过去。同一个版本再装一次等于修复。"""
        with self.locked(), Package(path) as package:
            self.recover()
            m, home = package.manifest, self.home
            cid = m["id"]
            self._compatible(m)
            how, now = home.current(cid)
            if how == "managed" and not older and version_key(m["version"]) < version_key(now):
                raise ManagerError("older_version", "现在装的是 %s，这个包是更旧的 %s。要用旧版请选「回退」。" % (now.partition("~")[0], m["version"]))
            os.makedirs(long(home.root), exist_ok=True)
            if real := private_copy(home.root):
                raise ManagerError("private_folder", "管理器是从另一个应用里启动的，Windows 会把文件放到只有那个应用看得见的地方：%s。\n"
                                   "请在文件资源管理器里双击「组件管理器.cmd」。" % real)
            for folder in home.folders(cid):   # 这个包已经装好了，只差切换，或者什么都不差
                if self._same(cid, folder, package) and not doctor.folder_problems(home, cid, folder, deep=True):
                    store.ensure_python(home, m["python"], self.report)
                    for model in m.get("models", []):
                        store.ensure_model(home, package, model, self._places(cid), network, self.report)
                    self._check(cid, folder)
                    if (how, now) != ("managed", folder) or read_json(home.record(cid)).get("run") != home.registration(m, folder)["run"]:
                        home.switch(cid, folder)
                    self.prune(cid)
                    return {"id": cid, "version": m["version"], "folder": folder, "changed": (how, now) != ("managed", folder)}
            table, packages = self._runtime(cid, m)
            self._room(package, table)
            store.ensure_python(home, m["python"], self.report)
            for model in m.get("models", []):
                store.ensure_model(home, package, model, self._places(cid), network, self.report)
            folder = self._new_folder(cid, m["version"])
            stage = home.scratch()
            os.makedirs(long(stage))
            step("unpack:stage")
            try:
                self._unpack(package, stage, table, packages)
            except ManagerError:
                remove_tree(stage)
                raise
            place(stage, home.component(cid) / folder, "version")
            if m["register"].get("hyperlink"):
                os.makedirs(long(home.work(cid)), exist_ok=True)
            try:
                self._check(cid, folder)
            except ManagerError:
                self._discard(home.component(cid) / folder)
                raise
            write_json(home.component(cid) / folder / "ready.json", {"schema": 1, "fingerprint": package.fingerprint}, "ready.json")
            keep = home.state(cid).get("previous")
            home.switch(cid, folder)
            if how == "managed" and doctor.folder_problems(home, cid, now, deep=False):   # 修复：坏掉的那份不当上一版
                home.save_state(cid, {**home.state(cid), "previous": keep}, "state.repaired")
            self.prune(cid)
            return {"id": cid, "version": m["version"], "folder": folder, "changed": True}

    def _compatible(self, m: dict) -> None:
        low, high = m["needs"]["contract"]
        if not low <= CONTRACT <= high:
            raise ManagerError("contract", "这个组件要用第 %d 版连接约定，管理器只认第 %d 版。请先更新%s。"
                               % (low if CONTRACT < low else high, CONTRACT, "组件管理器和如意" if CONTRACT < low else "这个组件"))

    def _same(self, cid: str, folder: str, package: Package) -> bool:
        try:
            return (read_json(self.home.component(cid) / folder / "ready.json") or {}).get("fingerprint") == package.fingerprint
        except (ValueError, AttributeError):
            return False

    def _new_folder(self, cid: str, version: str) -> str:
        taken, number = set(self.home.folders(cid)), 1
        while (name := version if number == 1 else "%s~%d" % (version, number)) in taken:
            number += 1
        return name

    def _old_record(self, cid: str):
        how, value = self.home.current(cid)
        if how == "external":
            return value
        try:
            return read_json(self.home.component(cid) / "external.json")
        except ValueError:
            return None

    def _places(self, cid: str) -> list[Path]:
        """旧安装的模型目录。里面有一模一样的文件就不用再下。"""
        out = []
        for value in (((self._old_record(cid) or {}).get("run") or {}).get("env") or {}).values():
            folder = Path(str(value))
            if folder.is_absolute() and folder.is_dir():
                out.append(folder)
                out += [p for p in folder.iterdir() if p.is_dir()]
        return out

    def _runtime(self, cid: str, m: dict):
        """要沿用的运行库：({相对名: [来源, 字节数, SHA-256]}, 包清单)。先看管理器自己装的上一版，再看旧安装。"""
        rules = m.get("adopt")
        if not rules:
            return {}, []
        how, now = self.home.current(cid)
        for folder in [now] * (how == "managed") + self.home.folders(cid):
            base = self.home.component(cid) / folder
            try:
                kept = read_json(base / "lib.json")
                old_python = self.home.manifest(cid, folder)["python"]
            except (ValueError, ManagerError):
                continue
            if not kept or old_python != m["python"]:
                continue
            have = {adopt.norm(p["name"]): p["version"] for p in kept["packages"]}
            if all(adopt.numbers(have.get(adopt.norm(n), "0")) >= adopt.numbers(v) for n, v in rules["needs"].items()):
                return {n: [base / "lib" / n, *row] for n, row in kept["files"].items()}, kept["packages"]
        record = self._old_record(cid)
        site = adopt.site_of(record) if record else None
        if site is None:
            raise ManagerError("runtime_missing", "「%s」要用显卡运行库，它有好几 GB，不在包里。请先按组件自己的说明装一次，再用管理器接管。" % m["name"])
        self.report.say("正在核对旧安装里的运行库……")
        table, packages = adopt.survey(site, rules["needs"], m["python"], adopt.python_of(record))
        return {n: [site / n, *row] for n, row in table.items()}, packages

    def _room(self, package: Package, table: dict) -> None:
        home, m = self.home, package.manifest
        final = home.component(m["id"]) / (m["version"] + "~99")
        longest = max([len(n) for n in package.files] + [len("lib/") + len(n) for n in table])
        for folder, name in ((final, longest), *((home.models / x["id"], max(map(len, x["files"]))) for x in m.get("models", []))):
            if os.name == "nt" and len(str(folder)) + 1 + name > PATH_MAX:
                raise ManagerError("path_too_long", "安装位置的路径太长，Windows 会找不到里面的文件（最长 %d 个字符，上限 %d）：%s\n请换一个更短的位置，例如 D:\\RuyiToolbox。"
                                   % (len(str(folder)) + 1 + name, PATH_MAX, home.root))
        need = sum(v[0] for v in package.files.values()) + 64 * 1048576
        need += sum(sum(v[0] for v in x["files"].values()) for x in m.get("models", []) if store.model_problems(home, x, deep=False))
        if any(path.drive.lower() != home.root.drive.lower() for path, *_ in list(table.values())[:1]):   # 同一个磁盘用硬链接，不占空间
            need += sum(row[1] for row in table.values())
        if free_bytes(home.root) < need:
            raise ManagerError("disk_full", "磁盘空间不够：还需要约 %d MB，%s 上只剩 %d MB。" % (need // 1048576, home.root.anchor, free_bytes(home.root) // 1048576))

    def _unpack(self, package: Package, stage: Path, table: dict, packages: list) -> None:
        report = self.report
        report.begin("解压并核对 " + package.manifest["name"], sum(v[0] for v in package.files.values()) + sum(v[1] for v in table.values()))
        for name, (size, sha) in package.files.items():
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
        """核对旧运行库的每个文件，再用硬链接放过来。显卡版有两万多个文件，分四路做。"""
        for folder in {target / Path(name).parent for name in table}:
            os.makedirs(long(folder), exist_ok=True)

        def one(item):
            name, (source, size, sha) = item
            if digest(source) != sha:
                raise ManagerError("file_damaged", "旧安装里的 %s 和它自己的清单不一致，运行库不能沿用。" % name)
            link_or_copy(source, target / name, size, sha)
            return size
        with ThreadPoolExecutor(4) as pool:
            try:
                for size in pool.map(one, table.items(), chunksize=1):
                    self.report.tick(size)
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise

    def _check(self, cid: str, folder: str) -> None:
        self.report.say("正在体检，会试着启动它一次……")
        step("before:doctor")
        rows = doctor.examine(self.home, cid, folder, deep=False)
        step("after:doctor")
        failed = [r for r in rows if r["status"] == "failed"]
        if failed:
            raise ManagerError("doctor_failed", "新版本没有通过体检，没有启用它：\n" + "\n".join("  - " + r["message"] for r in failed))

    def prune(self, cid: str) -> None:
        """只留现在用的和上一版。文件被占用就先留着，下次再清。"""
        home = self.home
        how, now = home.current(cid)
        if how not in ("managed", "external"):   # 停用着，或登记读不懂：分不清哪一版还要用，一个都不动
            return
        keep = {home.previous(cid), now if how == "managed" else None}
        for folder in home.folders(cid):
            if folder not in keep:
                self._discard(home.component(cid) / folder)

    # ── 回退 ───────────────────────────────────────────────────────────

    def rollback(self, cid: str) -> dict:
        with self.locked():
            self.recover()
            target = self.home.previous(cid)
            if target is None:
                raise ManagerError("no_previous", "没有可以回退的上一版。")
            if target == "external":
                record = read_json(self.home.component(cid) / "external.json")
                command = Path(str((record.get("run") or {}).get("command") or ""))
                if not command.is_file():
                    raise ManagerError("previous_gone", "管理器来之前的那份安装已经不在了：%s" % command)
            else:
                self._check(cid, target)
            self.home.switch(cid, target)
            return {"id": cid, "folder": target}

    # ── 卸载 ───────────────────────────────────────────────────────────

    def uninstall(self, cid: str, level: str) -> dict:
        """registration 只撤登记；program 再删程序；all 再把作品放进回收站。"""
        if level not in LEVELS:
            raise ManagerError("bad_level", "卸载方式只能是 %s" % "、".join(LEVELS))
        with self.locked():
            self.recover()
            home = self.home
            if cid not in home.components():
                raise ManagerError("not_installed", "没有装这个组件：%s" % cid)
            how, record = home.current(cid)
            state = home.state(cid)
            if how == "external":   # 旧办法装的：只撤登记，程序在用户自己的目录里，不归我们删
                write_json(home.component(cid) / "external.json", record, "external.json")
                state["previous"] = "external"
            home.save_state(cid, {**state, "removing": level}, "state.removing")
            return self._remove(cid, level)

    def _remove(self, cid: str, level: str) -> dict:
        home = self.home
        base = home.component(cid)
        how, now = home.current(cid)
        state = home.state(cid)
        if how == "managed":
            state["previous"] = now   # 只撤登记以后，「回退」能把它放回去
        home.forget(cid)
        busy = []
        if level != "registration":
            state["previous"] = None
            for folder in home.folders(cid):
                if not self._discard(base / folder):
                    busy.append(folder)
            if busy:
                raise ManagerError("in_use", "登记已经撤掉，但 %s 的文件正在被使用，还没有删。请关掉如意，再打开一次管理器，它会接着删完。" % cid)
        kept = 0
        if home.work(cid).is_dir():
            if level == "all":
                step("before:recycle")
                self.recycle(home.work(cid))
                step("after:recycle")
            else:
                kept = tree_bytes(home.work(cid))
        if level == "registration":
            home.save_state(cid, {**state, "removing": None}, "state.unregistered")
        else:
            remove_tree(base)
            step("removed:component")
            self.clean()
        return {"id": cid, "level": level, "workKeptBytes": kept, "work": str(home.work(cid)) if kept else ""}

    def clean(self) -> list[str]:
        """删掉没有任何组件在用的模型和 Python。调用方已拿着锁。"""
        home, models, pythons = self.home, set(), set()
        for cid in home.components():
            for folder in home.folders(cid):
                try:
                    m = home.manifest(cid, folder)
                except ManagerError:
                    return []   # 有一份清单读不出来，就不敢说谁没人用
                models |= {x["id"] for x in m.get("models", [])}
                pythons.add(m["python"])
        gone = []
        for shelf, used in ((home.models, models), (home.pythons, pythons)):
            if shelf.is_dir():
                gone += [row.name for row in shelf.iterdir() if row.name not in used and self._discard(row)]
        return gone

    # ── 看 ─────────────────────────────────────────────────────────────

    def list(self) -> list[dict]:
        out = []
        for cid in self.home.components():
            how, now = self.home.current(cid)
            folders = [f for f in self.home.folders(cid) if self.home.ready(cid, f)]
            name = cid
            if folders:
                name = self.home.manifest(cid, now if how == "managed" and now in folders else folders[-1])["name"]
            elif how == "external":
                name = str(now.get("name") or cid)
            version = now.partition("~")[0] if how == "managed" else str(now.get("version") or "") if how == "external" else ""
            out.append({"id": cid, "name": name, "registered": how, "version": version, "installed": folders, "previous": self.home.previous(cid),
                        "workBytes": tree_bytes(self.home.work(cid)) if self.home.work(cid).is_dir() else 0})
        return out
