from unittest.mock import patch

import pytest

from ruyi_manager.fsops import ManagerError
from ruyi_manager.home import Home, default_records


def test_explicit_records(tmp_path):
    with patch.dict("os.environ", {"RUYI_TOOLBOX_HOME": str(tmp_path), "RUYI_TOOLBOX_COMPONENTS_DIR": str(tmp_path / "中文目录")}):
        assert default_records() == tmp_path / "中文目录"


def test_custom_records_do_not_move_preferences(tmp_path, monkeypatch):
    monkeypatch.delenv("RUYI_TOOLBOX_ROOT", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("RUYI_TOOLBOX_HOME", str(tmp_path / "settings"))
    monkeypatch.setenv("RUYI_TOOLBOX_COMPONENTS_DIR", str(tmp_path / "registrations"))
    project = tmp_path / "manager.json"
    project.write_bytes(b'{"project":"mine"}')
    root = tmp_path / "box"
    Home(root).claim()
    assert project.read_bytes() == b'{"project":"mine"}'
    assert (tmp_path / "settings/manager.json").is_file()
    assert Home().root == root


@pytest.mark.parametrize("content", [b'{"project":"mine"}', b'null', b'{', b'{"root":"C:/box","project":"mine"}',
                                     b'{"root":"C:/box","schema":true}'])
def test_unrecognized_preferences_are_preserved(tmp_path, monkeypatch, content):
    monkeypatch.setenv("RUYI_TOOLBOX_ROOT", str(tmp_path / "default"))
    monkeypatch.setenv("RUYI_TOOLBOX_HOME", str(tmp_path))
    monkeypatch.delenv("RUYI_TOOLBOX_COMPONENTS_DIR", raising=False)
    prefs = tmp_path / "manager.json"
    prefs.write_bytes(content)
    with pytest.raises(ManagerError):
        Home(tmp_path / "box").claim()
    assert prefs.read_bytes() == content
