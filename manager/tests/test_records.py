import json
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


@pytest.fixture
def custom_records(tmp_path, monkeypatch):
    monkeypatch.delenv("RUYI_TOOLBOX_ROOT", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("RUYI_TOOLBOX_HOME", str(tmp_path / "settings"))
    records = tmp_path / "registrations"
    records.mkdir()
    monkeypatch.setenv("RUYI_TOOLBOX_COMPONENTS_DIR", str(records))
    return records


def test_disabled_installation_found_beside_custom_records(tmp_path, custom_records):
    root = tmp_path / "box"
    component = root / "components/asr-shim"
    (component / "1.0.0").mkdir(parents=True)
    (component / "1.0.0/ready.json").write_text("{}")
    (component / "state.json").write_text('{"schema":1,"off":"1.0.0"}')
    (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    saved = custom_records.parent / "manager.json"
    content = json.dumps({"schema": 1, "root": str(root)})
    saved.write_text(content)
    home = Home()
    assert home.root == root
    assert home.previous("asr-shim") == "1.0.0"
    assert not home.preferences.exists()
    assert saved.read_text() == content

    home.preferences.parent.mkdir()
    home.preferences.write_text("null")
    assert Home().root == tmp_path / "local/RuyiToolbox"
    home.preferences.write_text(json.dumps({"schema": 1, "root": str(tmp_path / "chosen")}))
    assert Home().root == tmp_path / "chosen"


@pytest.mark.parametrize("owned, data", [
    (False, {"schema": 1}), (True, {}), (True, {"schema": True}), (True, {"schema": 1, "project": "mine"}),
])
def test_custom_records_do_not_select_an_unverified_root(tmp_path, custom_records, owned, data):
    root = tmp_path / "box"
    root.mkdir()
    if owned:
        (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    saved = custom_records.parent / "manager.json"
    saved.write_text(json.dumps({**data, "root": str(root)}))
    assert Home(records=custom_records).root == tmp_path / "local/RuyiToolbox"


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
