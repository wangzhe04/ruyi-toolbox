from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest
import plan_component_move as move


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
def test_offline_only_refused():
    script = Path(__file__).resolve().parents[1] / "package-bundle.ps1"
    command = f". '{script}'; " + """
    $o = $script:ComponentOverrides['asr-stream']
    $sel = @{Offline='SenseVoice'; Streaming=''}
    $c = @{Id='asr-stream'; ModelKind='pair'; OfflineChoices=@(@{Name='SenseVoice'}); StreamingChoices=@()}
    try { Get-BundleWorkPlan @($c) @('asr-stream') @{'asr-stream'=$sel} @{}; exit 1 }
    catch { if ($_.Exception.Message -notmatch 'streaming') { throw } }
    try { & $o.BuildRegisterArgs $sel; exit 2 }
    catch { if ($_.Exception.Message -notmatch 'streaming') { throw } }
    $c.StreamingChoices = @(@{Name='Zipformer'; Dir='zip'; Bytes=1})
    $sel = @{Offline=''; Streaming='Zipformer'}
    $plan = Get-BundleWorkPlan @($c) @('asr-stream') @{'asr-stream'=$sel} @{}
    if ($plan['asr-stream'].Models[0].Name -ne 'Zipformer') { exit 3 }
    $argsBuilt = & $o.BuildRegisterArgs $sel
    if ($argsBuilt -contains '--offline-model-dir' -or $argsBuilt -notcontains '--model-dir') { exit 4 }
    exit 0
    """
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], check=True)


def test_custom_home(tmp_path):
    with patch.dict("os.environ", {"RUYI_TOOLBOX_HOME": str(tmp_path / "张三"), "RUYI_TOOLBOX_COMPONENTS_DIR": ""}), \
            patch.object(move, "plan", return_value={"components": []}) as plan:
        move.main(["--json"])
        assert plan.call_args.args[0] == tmp_path / "张三" / "components"
