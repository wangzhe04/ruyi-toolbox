from unittest.mock import patch

from ruyi_manager.home import default_records


def test_explicit_records(tmp_path):
    with patch.dict("os.environ", {"RUYI_TOOLBOX_HOME": str(tmp_path), "RUYI_TOOLBOX_COMPONENTS_DIR": str(tmp_path / "中文目录")}):
        assert default_records() == tmp_path / "中文目录"
