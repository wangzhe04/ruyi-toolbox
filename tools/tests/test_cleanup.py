import json
import os
from pathlib import Path
import subprocess

import pytest

import model_update

ROOT = Path(__file__).resolve().parents[2]


def test_no_unrestricted_recursive_purge():
    for name in ("tools/package-bundle.ps1", "asr-stream/scripts/download-model.ps1",
                 "asr-stream/scripts/install.ps1", "asr-shim/scripts/install.ps1"):
        script = (ROOT / name).read_text(encoding="utf-8-sig")
        for line in script.splitlines():
            if not line.strip().startswith("#"):
                assert "/MIR" not in line and not ("Remove-Item" in line and "-Recurse" in line), name


def test_model_update_does_not_resolve_a_redirect(tmp_path):
    target = tmp_path / "other"
    target.mkdir()
    link = tmp_path / "model"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        with pytest.raises(ValueError):
            model_update.child(tmp_path, "model")
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_bundle_cleanup_ignores_existing_directories_and_nested_junctions(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junction")
    family = tmp_path / "family"
    family.mkdir()
    photo = family / "photo.jpg"
    photo.write_bytes(b"photo")
    stage = tmp_path / "scratch"
    bundle = ROOT / "tools/package-bundle.ps1"
    command = f"""
    $ErrorActionPreference = 'Stop'
    . '{bundle}'
    Remove-DirLongPathSafe '{family}'
    New-BundleScratch '{stage}'
    New-Item -ItemType Junction -Path '{stage / "redirect"}' -Target '{family}' | Out-Null
    Remove-DirLongPathSafe '{stage}'
    """
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], check=True)
    try:
        assert photo.read_bytes() == b"photo"
        assert (stage / "redirect").lstat().st_file_attributes & 0x400
    finally:
        os.rmdir(stage / "redirect")


def _run_bundle_ps(tmp_path, body):
    bundle = ROOT / "tools/package-bundle.ps1"
    command = (
        "$ErrorActionPreference = 'Stop'\n"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        f". '{bundle}'\n"
        f"$testRoot = '{tmp_path}'\n"
        + body
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell 5.1 long paths")
def test_bundle_cleanup_removes_paths_over_260_chars(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $stage = Join-Path $testRoot 'stage'
    New-BundleScratch $stage
    $deepDir = $stage
    for ($i = 0; $i -lt 7; $i++) { $deepDir = Join-Path $deepDir ('d' + ('x' * 40) + $i) }
    [IO.Directory]::CreateDirectory('\\?\' + $deepDir) | Out-Null
    $deepFile = Join-Path $deepDir 'weights.bin'
    [IO.File]::WriteAllBytes('\\?\' + $deepFile, [byte[]](1, 2, 3))
    $ok = Remove-DirLongPathSafe $stage
    $result = [pscustomobject]@{
        fileLen = $deepFile.Length
        ok = [bool]$ok
        exists = [bool](Test-Path -LiteralPath $stage)
        tracked = [bool]$script:BundleScratch.ContainsKey($stage)
    }
    try { if ([IO.Directory]::Exists('\\?\' + $stage)) { [IO.Directory]::Delete('\\?\' + $stage, $true) } } catch {}
    $result | ConvertTo-Json -Compress
    """)
    assert data["fileLen"] > 260
    assert data["ok"] is True
    assert data["exists"] is False
    assert data["tracked"] is False


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_bundle_cleanup_failed_removal_can_be_retried(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $stage = Join-Path $testRoot 'stage'
    New-BundleScratch $stage
    Set-Content -LiteralPath (Join-Path $stage 'a.txt') -Value 'a'
    $lockedPath = Join-Path $stage 'z.lock'
    Set-Content -LiteralPath $lockedPath -Value 'lock'
    $fs = [IO.File]::Open($lockedPath, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    try {
        $ok1 = Remove-DirLongPathSafe $stage
        $tracked1 = $script:BundleScratch.ContainsKey($stage)
        $exists1 = Test-Path -LiteralPath $stage
    } finally {
        $fs.Dispose()
    }
    $ok2 = Remove-DirLongPathSafe $stage
    $exists2 = Test-Path -LiteralPath $stage
    $tracked2 = $script:BundleScratch.ContainsKey($stage)
    $result = [pscustomobject]@{
        ok1 = [bool]$ok1; tracked1 = [bool]$tracked1; exists1 = [bool]$exists1
        ok2 = [bool]$ok2; tracked2 = [bool]$tracked2; exists2 = [bool]$exists2
    }
    try { if ([IO.Directory]::Exists('\\?\' + $stage)) { [IO.Directory]::Delete('\\?\' + $stage, $true) } } catch {}
    $result | ConvertTo-Json -Compress
    """)
    assert data["ok1"] is False
    assert data["tracked1"] is True
    assert data["exists1"] is True
    assert data["ok2"] is True
    assert data["exists2"] is False
    assert data["tracked2"] is False


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_bundle_reports_cleaned_only_when_staging_is_cleaned(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $comp = Join-Path $testRoot 'repo\asr-shim'
    New-Item -ItemType Directory -Force -Path (Join-Path $comp 'ruyi_asr_shim'), (Join-Path $comp 'scripts'), (Join-Path $comp 'models\Qwen3-ASR-0.6B-hf') | Out-Null
    Set-Content -LiteralPath (Join-Path $comp 'pyproject.toml') -Value ('[project]' + "`r`n" + 'dependencies = []') -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'scripts\install.ps1') -Value '# fake' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'ruyi_asr_shim\__main__.py') -Value '' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'models\Qwen3-ASR-0.6B-hf\w.bin') -Value 'x' -Encoding ASCII
    $repo = Join-Path $testRoot 'repo'
    $sel = @{ 'asr-shim' = @('qwen3-asr-0.6b') }

    $script:okLogs = New-Object System.Collections.Generic.List[string]
    $okLog = { param($m) $script:okLogs.Add([string]$m) }
    $r = New-ToolboxBundle -RepoRoot $repo -ComponentIds @('asr-shim') -ModelSelection $sel `
        -OutputDir (Join-Path $testRoot 'out-ok') -ZipName 'ok' -Log $okLog -Report { param($s) }
    $normalOk = [bool]$r.Ok
    $zipExists = [bool](Test-Path -LiteralPath $r.ZipPath)
    $normalSaidCleaned = [bool](@($script:okLogs | Where-Object { $_ -match '已清理' }).Count -gt 0)

    $target = Join-Path $testRoot 'target'
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Set-Content -LiteralPath (Join-Path $target 'keep.txt') -Value 'keep'
    $script:cancelLogs = New-Object System.Collections.Generic.List[string]
    $cancelLog = { param($m) $script:cancelLogs.Add([string]$m) }
    $script:beforeScratch = @($script:BundleScratch.Keys)
    $script:trapStage = $null
    $script:keepTarget = $target
    $report = {
        param($s)
        if ($script:trapStage) { return }
        foreach ($k in @($script:BundleScratch.Keys)) {
            if ($script:beforeScratch -notcontains $k) {
                New-Item -ItemType Junction -Path (Join-Path $k 'keep-link') -Target $script:keepTarget | Out-Null
                $script:trapStage = $k
            }
        }
        $script:CancelRequested = $true
    }
    $cancelMsg = ''
    try {
        New-ToolboxBundle -RepoRoot $repo -ComponentIds @('asr-shim') -ModelSelection $sel `
            -OutputDir (Join-Path $testRoot 'out-cancel') -ZipName 'cancel' -Log $cancelLog -Report $report | Out-Null
    } catch {
        $cancelMsg = $_.Exception.Message
    }
    $cancelSaidCleaned = [bool](@($script:cancelLogs | Where-Object { $_ -match '已清理' }).Count -gt 0)
    $left = [string](Get-Variable BundleCleanupLeft -Scope Script -ValueOnly -ErrorAction SilentlyContinue)
    [string]$trapStage = $script:trapStage
    $stageStillExists = if ($trapStage) { [bool](Test-Path -LiteralPath $trapStage) } else { $false }
    $targetKept = [bool](Test-Path -LiteralPath (Join-Path $target 'keep.txt'))
    try {
        $guiCleanText = [string](Get-BundleCancelText '')
        $guiLeftText = [string](Get-BundleCancelText 'D:\kept-stage')
    } catch {
        $guiCleanText = ''
        $guiLeftText = ''
    }

    try {
        if ($trapStage) {
            $j = Join-Path $trapStage 'keep-link'
            if ([IO.Directory]::Exists($j)) { [IO.Directory]::Delete('\\?\' + $j, $false) }
            [void](Remove-DirLongPathSafe $trapStage)
        }
        if ($trapStage -and [IO.Directory]::Exists('\\?\' + $trapStage)) { [IO.Directory]::Delete('\\?\' + $trapStage, $true) }
    } catch {}

    [pscustomobject]@{
        normalOk = $normalOk; zipExists = $zipExists; normalSaidCleaned = $normalSaidCleaned
        cancelMsg = $cancelMsg; cancelSaidCleaned = $cancelSaidCleaned; left = $left
        trapStage = $trapStage; stageStillExists = $stageStillExists; targetKept = $targetKept
        guiCleanText = $guiCleanText; guiLeftText = $guiLeftText
    } | ConvertTo-Json -Compress
    """)
    assert data["normalOk"] is True
    assert data["zipExists"] is True
    assert data["normalSaidCleaned"] is True
    assert "已取消" in data["cancelMsg"]
    assert data["cancelSaidCleaned"] is False
    assert data["trapStage"]
    assert data["left"] == data["trapStage"]
    assert data["trapStage"] in data["cancelMsg"]
    assert data["stageStillExists"] is True
    assert data["targetKept"] is True
    assert "暂存文件已清理" in data["guiCleanText"]
    assert "D:\\kept-stage" in data["guiLeftText"] and "已清理" not in data["guiLeftText"]


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_bundle_unc_extended_path_and_existence_check(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $fromUnc = ConvertTo-ExtendedPath '\\host\share\temp\rtb-unc'
    $fromExtUnc = ConvertTo-ExtendedPath '\\?\UNC\host\share\temp\rtb-unc'
    $fromDrive = ConvertTo-ExtendedPath 'C:\temp\rtb-drive'
    $fromExtDrive = ConvertTo-ExtendedPath '\\?\C:\temp\rtb-drive'

    $stage = Join-Path $testRoot 'stage'
    New-BundleScratch $stage
    Copy-Item -Path Function:\ConvertTo-ExtendedPath -Destination Function:\ConvertTo-ExtendedPathSaved -Force
    try {
        function ConvertTo-ExtendedPath([string]$Path) { return 'C:\rtb-"bad' }
        $failedCheckOk = Remove-DirLongPathSafe $stage
        $trackedAfterFailedCheck = $script:BundleScratch.ContainsKey($stage)
        $stageKeptAfterFailedCheck = [bool](Test-Path -LiteralPath $stage)
    } finally {
        Copy-Item -Path Function:\ConvertTo-ExtendedPathSaved -Destination Function:\ConvertTo-ExtendedPath -Force
        Remove-Item -Path Function:\ConvertTo-ExtendedPathSaved -Force
    }

    $removedOk = Remove-DirLongPathSafe $stage
    $trackedAfterRemove = $script:BundleScratch.ContainsKey($stage)
    $absentOk = Remove-DirLongPathSafe $stage

    $trackedAbsent = Join-Path $testRoot 'absent-tracked'
    New-BundleScratch $trackedAbsent
    [IO.Directory]::Delete('\\?\' + $trackedAbsent, $true)
    $absentTrackedOk = Remove-DirLongPathSafe $trackedAbsent
    $absentTrackedStillRegistered = $script:BundleScratch.ContainsKey($trackedAbsent)

    [pscustomobject]@{
        fromUnc = $fromUnc; fromExtUnc = $fromExtUnc
        fromDrive = $fromDrive; fromExtDrive = $fromExtDrive
        failedCheckOk = [bool]$failedCheckOk
        trackedAfterFailedCheck = [bool]$trackedAfterFailedCheck
        stageKeptAfterFailedCheck = [bool]$stageKeptAfterFailedCheck
        removedOk = [bool]$removedOk; trackedAfterRemove = [bool]$trackedAfterRemove
        absentOk = [bool]$absentOk
        absentTrackedOk = [bool]$absentTrackedOk
        absentTrackedStillRegistered = [bool]$absentTrackedStillRegistered
    } | ConvertTo-Json -Compress
    """)
    assert data["fromUnc"] == r"\\?\UNC\host\share\temp\rtb-unc"
    assert data["fromExtUnc"] == r"\\?\UNC\host\share\temp\rtb-unc"
    assert data["fromDrive"] == r"\\?\C:\temp\rtb-drive"
    assert data["fromExtDrive"] == r"\\?\C:\temp\rtb-drive"
    assert data["failedCheckOk"] is False
    assert data["trackedAfterFailedCheck"] is True
    assert data["stageKeptAfterFailedCheck"] is True
    assert data["removedOk"] is True
    assert data["trackedAfterRemove"] is False
    assert data["absentOk"] is True
    assert data["absentTrackedOk"] is True
    assert data["absentTrackedStillRegistered"] is False


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_bundle_uncreated_staging_not_reported_as_leftover(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $realTemp = Join-Path $testRoot 'real-temp'
    New-Item -ItemType Directory -Force -Path $realTemp | Out-Null
    $linkTemp = Join-Path $testRoot 'temp-link'
    New-Item -ItemType Junction -Path $linkTemp -Target $realTemp | Out-Null
    $env:TEMP = $linkTemp
    $env:TMP = $linkTemp
    $tempPathNow = [System.IO.Path]::GetTempPath()
    $beforeKeys = @($script:BundleScratch.Keys)

    $comp = Join-Path $testRoot 'repo\asr-shim'
    New-Item -ItemType Directory -Force -Path (Join-Path $comp 'ruyi_asr_shim'), (Join-Path $comp 'scripts') | Out-Null
    Set-Content -LiteralPath (Join-Path $comp 'pyproject.toml') -Value ('[project]' + "`r`n" + 'dependencies = []') -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'scripts\install.ps1') -Value '# fake' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'ruyi_asr_shim\__main__.py') -Value '' -Encoding ASCII
    $repo = Join-Path $testRoot 'repo'

    $threw = $false
    $msg = ''
    try {
        New-ToolboxBundle -RepoRoot $repo -ComponentIds @('asr-shim') -ModelSelection @{} `
            -OutputDir (Join-Path $testRoot 'out-link-temp') -ZipName 'bundle' -Report { param($s) } | Out-Null
    } catch {
        $threw = $true
        $msg = $_.Exception.Message
    }
    $left = [string](Get-Variable BundleCleanupLeft -Scope Script -ValueOnly -ErrorAction SilentlyContinue)
    $createdCount = @(Get-ChildItem -LiteralPath $realTemp -Force).Count
    $newTracked = @($script:BundleScratch.Keys | Where-Object { $beforeKeys -notcontains $_ }).Count
    [IO.Directory]::Delete($linkTemp, $false)

    [pscustomobject]@{
        tempPathNow = $tempPathNow; linkTemp = $linkTemp
        threw = $threw; msg = $msg; left = $left
        createdCount = $createdCount; newTracked = $newTracked
    } | ConvertTo-Json -Compress
    """)
    assert str(data["tempPathNow"]).rstrip("\\").lower() == str(data["linkTemp"]).lower()
    assert data["createdCount"] == 0
    assert data["newTracked"] == 0
    assert data["threw"] is True
    assert "Link or mount" in data["msg"]
    assert "Leftovers kept at" not in data["msg"]
    assert data["left"] == ""


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_offline_verification_leftovers_reported_on_cancel(tmp_path):
    data = _run_bundle_ps(tmp_path, r"""
    $comp = Join-Path $testRoot 'repo\asr-shim'
    New-Item -ItemType Directory -Force -Path (Join-Path $comp 'ruyi_asr_shim'), (Join-Path $comp 'scripts'), (Join-Path $comp 'models\Qwen3-ASR-0.6B-hf') | Out-Null
    Set-Content -LiteralPath (Join-Path $comp 'pyproject.toml') -Value ('[project]' + "`r`n" + 'dependencies = []') -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'scripts\install.ps1') -Value '# fake' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'ruyi_asr_shim\__main__.py') -Value '' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $comp 'models\Qwen3-ASR-0.6B-hf\w.bin') -Value 'x' -Encoding ASCII
    $repo = Join-Path $testRoot 'repo'
    $sel = @{ 'asr-shim' = @('qwen3-asr-0.6b') }

    $fakeBin = Join-Path $testRoot 'fake-bin'
    New-Item -ItemType Directory -Force -Path $fakeBin | Out-Null
    Set-Content -LiteralPath (Join-Path $fakeBin 'uv.cmd') -Value '@exit /b 0' -Encoding ASCII
    $env:PATH = $fakeBin + ';' + $env:PATH

    Copy-Item -Path Function:\Invoke-ExternalLogged -Destination Function:\Invoke-ExternalLoggedSaved -Force
    $script:beforeScratch = @($script:BundleScratch.Keys)
    $script:verifyTmp = $null
    $script:lockFs = $null
    $script:startedVerify = $false

    function Invoke-ExternalLogged {
        param($FilePath, $Arguments, $TimeoutSec, $StallSec, $LineFilter, $Log, $Indent, $EnvVars)
        if (-not $script:verifyTmp) {
            $found = @($script:BundleScratch.Keys | Where-Object { $script:beforeScratch -notcontains $_ -and (Split-Path -Leaf $_) -like 'rtb-verify-*' })
            $script:verifyTmp = $found[0]
            $lockPath = Join-Path $script:verifyTmp 'locked.bin'
            Set-Content -LiteralPath $lockPath -Value 'x' -Encoding ASCII
            $script:lockFs = [IO.File]::Open($lockPath, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        }
        throw '已取消。'
    }

    $triggerLog = {
        param($m)
        if (-not $script:startedVerify) {
            $script:startedVerify = $true
            Test-OfflineWheels -Comp @{} -Plan @{} -WheelsDir $testRoot -PyVer '3.12' -Log { param($m) } | Out-Null
        }
    }

    $threw = $false
    $msg = ''
    try {
        New-ToolboxBundle -RepoRoot $repo -ComponentIds @('asr-shim') -ModelSelection $sel `
            -OutputDir (Join-Path $testRoot 'out-verify') -ZipName 'bundle' -Log $triggerLog -Report { param($s) } | Out-Null
    } catch {
        $threw = $true
        $msg = $_.Exception.Message
    }
    $left = [string](Get-Variable BundleCleanupLeft -Scope Script -ValueOnly -ErrorAction SilentlyContinue)
    $guiText = Get-BundleCancelText $left
    $verifyTmp = [string]$script:verifyTmp
    $stillThere = [bool]($verifyTmp -and (Test-Path -LiteralPath $verifyTmp))

    if ($script:lockFs) { $script:lockFs.Dispose(); $script:lockFs = $null }
    Copy-Item -Path Function:\Invoke-ExternalLoggedSaved -Destination Function:\Invoke-ExternalLogged -Force
    Remove-Item -Path Function:\Invoke-ExternalLoggedSaved -Force
    $cleanedAfterUnlock = $false
    if ($verifyTmp) { $cleanedAfterUnlock = [bool](Remove-DirLongPathSafe $verifyTmp) }
    $trackedAfterUnlock = [bool]($verifyTmp -and $script:BundleScratch.ContainsKey($verifyTmp))

    [pscustomobject]@{
        startedVerify = [bool]$script:startedVerify
        threw = $threw; msg = $msg; left = $left; guiText = $guiText
        verifyTmp = $verifyTmp; stillThere = $stillThere
        cleanedAfterUnlock = $cleanedAfterUnlock; trackedAfterUnlock = $trackedAfterUnlock
    } | ConvertTo-Json -Compress
    """)
    assert data["startedVerify"] is True
    assert data["threw"] is True
    assert "已取消" in data["msg"]
    assert data["verifyTmp"]
    assert data["stillThere"] is True
    assert data["left"] == data["verifyTmp"]
    assert data["verifyTmp"] in data["msg"]
    assert data["verifyTmp"] in data["guiText"] and "已清理" not in data["guiText"]
    assert data["cleanedAfterUnlock"] is True
    assert data["trackedAfterUnlock"] is False
