import io
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from ruyi_asr_stream import registry


def test_custom_home():
    user = Path("用户") / "中文目录"
    with patch.object(Path, "home", return_value=user):
        assert registry.components_dir({}) == user / ".ruyi-toolbox" / "components"
        env = {"RUYI_TOOLBOX_HOME": str(user / "新家")}
        assert registry.components_dir(env) == user / "新家" / "components"
        env[registry.DIR_ENV] = str(user / "直接指定")
        assert registry.components_dir(env) == user / "直接指定"


def test_old_copy_cannot_unregister_new_one(tmp_path):
    env = {registry.DIR_ENV: str(tmp_path)}
    path = registry.registration_path(env)
    for run in [{"cwd": str(tmp_path), "command": sys.executable},
                {"cwd": registry._package_root(), "command": str(tmp_path / "new.exe")}, {}]:
        data = json.dumps({"id": registry.COMPONENT_ID, "run": run})
        path.write_text(data)
        assert registry.unregister(env, io.StringIO()) != 0
        assert path.read_text() == data


def test_unregister_only_own_record(tmp_path):
    env = {registry.DIR_ENV: str(tmp_path)}
    path = registry.registration_path(env)
    record = {"id": registry.COMPONENT_ID, "run": {"cwd": registry._package_root(), "command": sys.executable}}
    for data in ("{", json.dumps({**record, "managedBy": "ruyi-manager"})):
        path.write_text(data)
        assert registry.unregister(env, io.StringIO()) != 0
        assert path.read_text() == data
    registry.write_record(record, path)
    assert registry.unregister(env, io.StringIO()) == 0
    assert not path.exists()
    assert registry.unregister(env, io.StringIO()) == 0


@contextmanager
def redirect(link, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        yield
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_unrelated_junction_before_toolbox_is_kept(tmp_path):
    box, shared, prefs = tmp_path / "box", tmp_path / "shared", tmp_path / "prefs"
    component = box / registry.COMPONENT_ID
    component.mkdir(parents=True)
    shared.mkdir()
    env = {registry.DIR_ENV: str(prefs / "components")}
    path = registry.registration_path(env)
    record = {"id": registry.COMPONENT_ID, "run": {"cwd": str(component), "command": sys.executable}}
    saved = box / path.name
    saved.write_text(json.dumps(record))
    with redirect(prefs, shared), redirect(shared / "components", box), patch.object(registry, "_package_root", return_value=str(component)):
        with pytest.raises(OSError):
            registry.write_record({}, path)
        assert registry.unregister(env, io.StringIO()) != 0
        assert json.loads(saved.read_bytes()) == record


def test_registration_inside_moved_toolbox(tmp_path):
    box, old = tmp_path / "moved", tmp_path / "old"
    component = box / registry.COMPONENT_ID
    component.mkdir(parents=True)
    env = {registry.DIR_ENV: str(old / "registry/components")}
    path = registry.registration_path(env)
    record = {"id": registry.COMPONENT_ID, "run": {"cwd": str(component), "command": sys.executable}}
    with redirect(old, box), patch.object(registry, "_package_root", return_value=str(component)):
        registry.write_record(record, path)
        assert (box / "registry/components" / path.name).is_file()
        assert registry.unregister(env, io.StringIO()) == 0
        assert not path.exists()
        with redirect(box / "registry/nested", box / "registry/components"):
            env[registry.DIR_ENV] = str(old / "registry/nested")
            registry.write_record(record, path)
            with pytest.raises(OSError):
                registry.write_record({}, registry.registration_path(env))
            assert registry.unregister(env, io.StringIO()) != 0
            assert json.loads(path.read_bytes()) == record


def test_registration_in_moved_home_folder(tmp_path):
    target = tmp_path / "outside"
    (target / "components").mkdir(parents=True)
    home = tmp_path / "user" / ".ruyi-toolbox"
    home.parent.mkdir(parents=True)
    record = {"id": registry.COMPONENT_ID, "run": {"cwd": registry._package_root(), "command": sys.executable}}
    with redirect(home, target):
        env = {"RUYI_TOOLBOX_HOME": str(home)}
        path = registry.registration_path(env)
        registry.write_record(record, path)
        assert (target / "components" / path.name).is_file()
        assert registry.unregister(env, io.StringIO()) == 0
        assert not (target / "components" / path.name).exists()
        # 旧登记里写的是联接那边的路径，用实际位置也认得出是同一份安装。
        registry.write_record({"id": registry.COMPONENT_ID, "run": {"cwd": str(target / "components"), "command": str(target / "components/python.exe")}}, path)
        with patch.object(registry, "_package_root", return_value=str(target / "components")), patch.object(sys, "executable", str(target / "components/python.exe")):
            assert registry.unregister({"RUYI_TOOLBOX_HOME": str(target)}, io.StringIO()) == 0
        assert not (target / "components" / path.name).exists()


def test_registration_in_moved_components_folder(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    folder = tmp_path / "user" / "components"
    folder.parent.mkdir(parents=True)
    record = {"id": registry.COMPONENT_ID, "run": {"cwd": registry._package_root(), "command": sys.executable}}
    with redirect(folder, target):
        env = {registry.DIR_ENV: str(folder)}
        path = registry.registration_path(env)
        registry.write_record(record, path)
        assert (target / path.name).is_file()
        assert registry.unregister(env, io.StringIO()) == 0
        assert not (target / path.name).exists()


def test_record_replaced_during_unregister(tmp_path):
    env = {registry.DIR_ENV: str(tmp_path)}
    path = registry.registration_path(env)
    registry.write_record({"id": registry.COMPONENT_ID, "run": {"cwd": registry._package_root(), "command": sys.executable}}, path)
    read = json.load
    newer = {"id": registry.COMPONENT_ID, "managedBy": "ruyi-manager"}

    def switch(stream):
        value = read(stream)
        try:
            registry.write_record(newer, path)
        except PermissionError:
            assert os.name == "nt"
        return value

    with patch.object(json, "load", side_effect=switch) as checking:
        code = registry.unregister(env, io.StringIO())
        checking.assert_called_once()
    if os.name == "nt":
        assert code == 0 and not path.exists()
    else:
        assert code != 0 and json.loads(path.read_bytes()) == newer
