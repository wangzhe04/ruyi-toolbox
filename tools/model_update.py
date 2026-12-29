"""Apply a Qwen model-only bundle using the registered installation's Python."""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
import shutil
import sys
import uuid


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def first_redirect(path):
    for part in (*reversed(path.parents), path):
        if part == part.parent:
            continue
        try:
            info = part.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or os.path.ismount(part):
            return part


def plain(path):
    path = Path(os.path.abspath(path))
    if part := first_redirect(path):
        raise ValueError("不能使用链接或挂载点 / Link or mount: " + str(part))
    return path


def child(root, name):
    if Path(name).anchor or ".." in Path(name).parts or not Path(name).parts:
        raise ValueError("模型路径越界：" + name)
    return plain(root / name)


def listing(root):
    for path in plain(root).iterdir():
        if plain(path).is_dir():
            yield from listing(path)
        else:
            yield path


def rollback(root, files, identity):
    """Only entries copied from the manifest, still under our original directory."""
    if not os.path.samestat(plain(root).stat(), identity):
        return
    directories = {root}
    for name in files:
        path = child(root, name)
        directories.update(p for p in path.parents if p.is_relative_to(root))
        path.unlink(missing_ok=True)
    for directory in sorted(directories, key=lambda p: -len(p.parts)):
        try:
            directory.rmdir()
        except OSError:
            if directory.exists():
                print("已保留 / Kept:", directory, file=sys.stderr)


def verify(root, files):
    actual = {p.relative_to(root).as_posix() for p in listing(root)}
    if actual != set(files):
        raise ValueError("模型文件清单不一致：" + str(root))
    for name, expected in files.items():
        if digest(child(root, name)) != expected:
            raise ValueError("模型文件校验失败：" + name)


def apply(bundle, record_path):
    manifest = json.loads((bundle / "bundle-manifest.json").read_text(encoding="utf-8-sig"))
    # 工具箱或登记目录自己可以搬迁。读登记前检查下级目录，加载组件前核对安装位置。
    record_path = Path(os.path.abspath(record_path))
    alias = first_redirect(record_path)
    if alias:
        if alias == record_path:
            raise ValueError("登记文件不能是链接 / Link or mount: " + str(alias))
        toolbox = alias.resolve(strict=True)
        if alias.is_relative_to(toolbox):
            raise ValueError("登记路径包含链接或挂载点 / Link or mount: " + str(alias))
        record_path = plain(toolbox / record_path.relative_to(alias))
    original = record_path.read_bytes()
    record = json.loads(original)
    if manifest.get("mode") != "model-update" or record.get("id") != "asr-shim":
        raise ValueError("不是有效的 Qwen 增量包或安装登记")
    cwd = Path(record["run"]["cwd"])
    if alias:
        # 工具箱搬走时安装目录在联接指向的目录里；登记目录自己搬走时，安装在别处也照样认。
        inside = toolbox / cwd.relative_to(alias) if cwd.is_relative_to(alias) else cwd
        if inside.is_relative_to(toolbox) and first_redirect(inside) is not None:
            raise ValueError("登记路径包含链接或挂载点 / Link or mount: " + str(alias))
    if not cwd.is_absolute() or not (cwd / "ruyi_asr_shim" / "__init__.py").is_file():
        raise ValueError("原安装目录已失效，请先重新安装并登记 asr-shim")
    sys.path.insert(0, str(cwd))
    from ruyi_asr_shim.autopick import CANDIDATES, catalog, looks_installed
    from ruyi_asr_shim.registry import self_check, write_record

    env = record["run"].setdefault("env", {})
    old_model = env.get("RUYI_ASR_MODEL_DIR")
    root = Path(env.get("RUYI_ASR_MODELS_ROOT") or (str(Path(old_model).parent) if old_model else str(cwd / "models")))
    if not root.is_absolute():
        raise ValueError("登记中的模型目录不是绝对路径")
    # 安装所在的工具箱可以整体搬迁，组件中的 models 和子目录不能跳转。
    if root.is_relative_to(cwd):
        root = cwd.parent.resolve() / cwd.name / root.relative_to(cwd)
    root = plain(root)
    if old_model and Path(old_model).name not in {c.dirname for c in CANDIDATES}:
        raise ValueError("旧安装使用自定义模型目录，无法自动合并；请先用标准 models 目录重新登记")
    providers = [p for p in record["provides"] if p.get("type") == "asr"]
    if not providers:
        raise ValueError("旧登记缺少 ASR 模型信息")
    check = self_check(record["run"]["command"], str(cwd), "", str(root))
    if not check.ok:
        raise ValueError("原安装自检失败：" + "；".join(check.problems))
    components = manifest["components"]
    if len(components) != 1 or components[0]["id"] != "asr-shim" or not components[0]["modelFiles"]:
        raise ValueError("增量包必须包含 Qwen 模型")
    models = components[0]["modelFiles"]
    allowed = {c.dirname for c in CANDIDATES}
    for name, files in models.items():
        if name not in allowed or not files:
            raise ValueError("旧组件不支持此模型，请先升级组件：" + name)
        source = child(bundle / "asr-shim" / "models", name)
        verify(source, files)
        if not looks_installed(str(source)):
            raise ValueError("模型缺少配置或权重：" + name)
    print("找到原安装：", cwd, flush=True)
    print("模型将补充到：", root, flush=True)
    added = []
    try:
        for name, files in models.items():
            dest = child(root, name)
            if dest.exists():
                verify(dest, files)
                print("模型已存在且校验通过：", name, flush=True)
                continue
            stage = root / (".ruyi-model-" + uuid.uuid4().hex)
            stage.mkdir()
            identity = stage.stat()
            try:
                print("正在复制模型：", name, flush=True)
                shutil.copytree(bundle / "asr-shim" / "models" / name, stage, dirs_exist_ok=True)
                verify(stage, files)
                stage.rename(dest)
                added.append((dest, files, identity))
            finally:
                if plain(stage).exists():
                    rollback(stage, files, identity)
        check = self_check(record["run"]["command"], str(cwd), "", str(root))
        if not check.ok:
            raise ValueError("；".join(check.problems))
        env["RUYI_ASR_MODELS_ROOT"] = str(root)
        env.pop("RUYI_ASR_MODEL_DIR", None)
        env["RUYI_ASR_MODEL"] = "auto"
        for provider in providers:
            provider["model"] = "qwen3-asr-auto"
            provider["models"] = catalog(str(root))
        if plain(record_path).read_bytes() != original:
            raise ValueError("登记已更改，请重新运行。 / Registration changed. Run setup again.")
        write_record(record, record_path)
    except Exception:
        # 另一个窗口可能已经登记了刚写好的模型。
        if added and plain(record_path).is_file() and record_path.read_bytes() == original:
            for path, files, identity in added:
                rollback(path, files, identity)
        raise
    print("模型补充完成，登记已更新。重启如意工作台后可选择 1.7B。", flush=True)


if __name__ == "__main__":
    try:
        apply(plain(sys.argv[1]), Path(sys.argv[2]))
    except Exception as exc:
        print("补充模型失败：" + str(exc), file=sys.stderr)
        sys.exit(1)
