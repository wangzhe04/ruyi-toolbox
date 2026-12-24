"""把一个组件做成组件包（开发者用，不随管理器发布）。

    python manager/pack.py asr-stream --wheels <轮子缓存> --out dist
    python manager/pack.py asr-stream --with-models <模型文件夹的上一级>     # 自己搬到离线电脑用，不要公开发布

组件文件夹里的 package.json 写身份、许可和登记；requirements-win.txt 写带摘要的依赖。
每个要打包的文件都必须归到某一项许可名下，每个 .dll 还要被点名；少一项就停下，不出包。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ruyi_manager.fsops import ManagerError, digest  # noqa: E402
from ruyi_manager.package import SCHEMA, SUFFIX, Package, bad, check_manifest, safe_name  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WHEN = (2026, 1, 1, 0, 0, 0)   # 固定时间戳：同样的输入打出同样的包
REQUIREMENT = re.compile(r"([A-Za-z0-9._-]+)==([^\s;]+)\s+--hash=sha256:([0-9a-f]{64})")
REFUSED = re.compile(r"(?i)(^|[^L])A?GPL|(?<!Lesser )General Public|\bNC\b|non.?commercial|SSPL|BUSL|Business Source|proprietary|unknown|未写明")
# GCC 的运行库是 GPL，但带着「运行库例外」：编进别的程序里可以按那个程序的许可分发。只放过写明这个例外的。
EXCEPTION = re.compile(r"GPL-3\.0-or-later WITH GCC-exception-3\.1")
OWN_SPEC = {"app", "drop", "fetch"}

START = '''"""由组件包生成。只用包里的程序和依赖，不受电脑上别的 Python 影响。"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "app"), os.path.join(HERE, "lib")]
sys.argv[0] = os.path.join(HERE, "start.py")
runpy.run_module("%s", run_name="__main__", alter_sys=True)
'''


def pattern(glob: str):
    """* 不跨文件夹，** 跨。"""
    return re.compile("".join({"**": ".*", "*": "[^/]*"}.get(p, re.escape(p)) for p in re.split(r"(\*\*|\*)", glob)))


def wheels(folder: Path, cache: Path) -> list[Path]:
    """按 requirements-win.txt 备齐轮子。缺的只从 PyPI 下，摘要不对就停。"""
    listing = folder / "requirements-win.txt"
    if not listing.is_file():
        return []
    out = []
    cache.mkdir(parents=True, exist_ok=True)
    for line in listing.read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        match = REQUIREMENT.fullmatch(line)
        if not match:
            raise bad("requirements-win.txt 里这一行没有写成 名字==版本 --hash=sha256:…：%s" % line)
        name, version, sha = match.groups()

        def find():
            stem = re.sub(r"[-_.]+", "_", name).lower() + "-" + version + "-"
            return next((p for p in cache.glob("*.whl") if re.sub(r"[-_.]+", "_", p.name.split("-")[0]).lower() + p.name[len(p.name.split("-")[0]):] >= stem
                         and (re.sub(r"[-_.]+", "_", p.name.split("-")[0]).lower() + p.name[len(p.name.split("-")[0]):]).startswith(stem) and digest(p) == sha), None)
        wheel = find()
        if wheel is None:
            subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check", "--no-deps", "--only-binary=:all:",
                            "--python-version", "3.12", "--platform", "win_amd64", "--index-url", "https://pypi.org/simple", "-d", str(cache), name + "==" + version], check=True)
            wheel = find()
        if wheel is None:
            raise bad("%s %s 的轮子和写明的摘要不一致" % (name, version))
        out.append(wheel)
    return out


def fetched(cache: Path, row: dict) -> bytes:
    kept, last = cache / (row["sha256"] + ".bin"), ""
    if kept.is_file() and digest(kept) == row["sha256"]:
        return kept.read_bytes()
    for url in row["urls"]:
        try:
            with urllib.request.urlopen(url, timeout=60) as answer:
                data = answer.read()
        except OSError as exc:
            last = str(exc)
            continue
        if hashlib.sha256(data).hexdigest() == row["sha256"]:
            cache.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(data)
            return data
        last = "取到的文件和写死的摘要不一致"
    raise bad("取不到 %s：%s" % (row["file"], last))


def collect(folder: Path, spec: dict, cache: Path) -> dict[str, bytes]:
    """包里除许可原文以外的全部文件。"""
    files: dict[str, bytes] = {"start.py": (START % spec["register"]["module"]).encode()}
    for name in spec["app"]:
        for path in sorted((folder / name).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files["app/" + path.relative_to(folder).as_posix()] = path.read_bytes()
    for wheel in wheels(folder, cache):
        with zipfile.ZipFile(wheel) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                parts = info.filename.split("/")
                if parts[0].endswith(".data"):
                    if parts[1] not in ("purelib", "platlib"):   # 启动小程序和头文件用不上；data/Scripts 里是同一批 DLL 的第二份
                        continue
                    parts = parts[2:]
                files["lib/" + "/".join(parts)] = archive.read(info)
    for row in spec.get("fetch", []):   # 不进 git 的小模型：打包时从原站取，摘要写死
        files[row["file"]] = fetched(cache, row)
    drop = [pattern(g) for g in spec.get("drop", [])]
    return {name: data for name, data in files.items() if not any(d.fullmatch(name) for d in drop)}


def licences(folder: Path, spec: dict, files: dict[str, bytes]) -> tuple[list, dict[str, bytes]]:
    """核对每个文件都有归属，并把许可原文收进包里。"""
    rows, texts, rules = [], {}, []
    for entry in spec.get("licences") or []:
        entry = dict(entry)
        name = str(entry.get("name") or "?")
        if REFUSED.search(EXCEPTION.sub("", str(entry.get("licence") or "unknown"))):
            raise bad("「%s」的许可 %s 不能随包分发" % (name, entry.get("licence")), "licence_refused")
        source = entry.pop("text", None)
        if entry.get("part") != "weights" or source or entry.get("files"):   # 随包的权重也要有原文
            if not source:
                raise bad("「%s」没有附上许可原文" % name, "licence_missing")
            data = files.get(source) if source.startswith("lib/") else ((ROOT / source).read_bytes() if (ROOT / source).is_file() else None)
            if not data or not data.strip():
                raise bad("找不到「%s」的许可原文：%s" % (name, source), "licence_missing")
            entry["text"] = "licences/%s.txt" % re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
            if texts.setdefault(entry["text"], data) != data:
                raise bad("两项许可写到了同一个文件 %s" % entry["text"], "licence_missing")
        for glob in entry.get("files", []):
            rules.append((glob, pattern(glob), [0]))
        rows.append(entry)
    for name in files:
        mine = [r for r in rules if r[1].fullmatch(name)]
        if name.lower().endswith((".dll", ".exe")):   # 内嵌的库最容易被忽略：要点到文件名，不能只靠 ** 盖过去
            mine = [r for r in mine if len(r[0].rpartition("/")[2].partition("*")[0]) >= 4]   # 至少写出名字的开头
        if not mine:
            raise bad("没有写明这个文件的许可：%s" % name, "licence_missing")
        for rule in mine:
            rule[2][0] += 1
    unused = [r[0] for r in rules if not r[2][0]]
    if unused:
        raise bad("许可里写了包里没有的文件：%s" % "、".join(unused), "licence_missing")
    return rows, texts


def build(folder: Path, cache: Path, out: Path, models: Path | None = None) -> Path:
    spec = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    if not isinstance(spec.get("sendsOut"), bool):   # 少了它，如意按「可能会离开这台电脑」算，隐私保护打开时语音输入就用不了
        raise bad("sendsOut 应写明 true 或 false：交给组件的内容会不会离开这台电脑")
    files = collect(folder, spec, cache)
    rows, texts = licences(folder, spec, files)
    files.update(texts)
    manifest = {"schema": SCHEMA, **{k: v for k, v in spec.items() if k not in OWN_SPEC}, "licences": rows}
    manifest["sizeMiB"] = {"program": -(-sum(map(len, files.values())) // 1048576),
                           "models": -(-sum(v[0] for m in manifest.get("models", []) for v in m["files"].values()) // 1048576)}
    check_manifest(manifest)
    table = {safe_name(n): [len(d), hashlib.sha256(d).hexdigest()] for n, d in sorted(files.items())}
    out.mkdir(parents=True, exist_ok=True)
    target = out / ("%s-%s%s%s" % (manifest["id"], manifest["version"], "-with-models" if models else "", SUFFIX))
    draft = target.with_name(target.name + ".part")
    with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        def put(name, data):
            info = zipfile.ZipInfo(name, WHEN)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(info, data)
        put("component.json", (json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode())
        put("files.json", (json.dumps(table, ensure_ascii=False, indent=0) + "\n").encode())
        for name in sorted(files):
            put(name, files[name])
        for model in manifest.get("models", []) if models else []:
            for name, (size, sha) in model["files"].items():
                source = models / model.get("folder", model["id"]) / name
                if not source.is_file() and model.get("optional"):
                    continue
                if source.stat().st_size != size or digest(source) != sha:
                    raise bad("模型文件和清单不一致：%s" % source)
                info = zipfile.ZipInfo("models/%s/%s" % (model["id"], name), WHEN)
                info.external_attr = 0o644 << 16
                with open(source, "rb") as src, archive.open(info, "w", force_zip64=True) as dst:
                    while block := src.read(1 << 20):
                        dst.write(block)
    Package(draft).close()
    draft.replace(target)
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("component", help="组件文件夹，例如 asr-stream")
    ap.add_argument("--wheels", type=Path, default=Path(tempfile.gettempdir()) / "ruyi-wheels")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--with-models", type=Path, help="把模型也装进包里；给模型文件夹的上一级")
    args = ap.parse_args(argv)
    folder = Path(args.component) if Path(args.component).is_absolute() else ROOT / args.component
    try:
        target = build(folder, args.wheels, args.out, args.with_models)
    except ManagerError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("%s  %d MB  SHA-256 %s" % (target, target.stat().st_size // 1048576, digest(target)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
