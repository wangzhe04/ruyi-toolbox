import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from ruyi_asr_stream import registry


def test_custom_home():
    user = Path("用户") / "张三"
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
