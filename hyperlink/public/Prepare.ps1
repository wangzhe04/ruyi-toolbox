# Windows PowerShell 5.1. Use the fixed sibling staging directories only.
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
function Assert-BundleFolder([string]$relative) {
    $expected = [IO.Path]::GetFullPath((Join-Path $root $relative))
    if (-not $expected.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) {throw 'Invalid bundle path'}
    $item = Get-Item -LiteralPath $expected -Force
    if (-not $item.PSIsContainer -or $item.FullName -ne $expected -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a normal directory: $relative"
    }
    return $expected
}
$offline = Assert-BundleFolder 'Offline'
$online = Assert-BundleFolder 'Online'
$wheel = Join-Path $online 'Motion\tools\cache\torch-2.9.1+cu128-cp311-cp311-win_amd64.whl'
$env:RUYI_TORCH_WHEEL = $wheel
$env:PYTHONDONTWRITEBYTECODE = '1'
foreach ($component in 'Motion','ASR') {
    $directory = Assert-BundleFolder "Online\$component"
    $name = "Ruyi$component"
    $target = [IO.Path]::GetFullPath((Join-Path $offline $name))
    if (Test-Path -LiteralPath $target) {
        $ready = Assert-BundleFolder "Offline\$name"
        if (Test-Path -LiteralPath (Join-Path $directory $name)) {throw "Two copies of $name. Extract this release in a new directory."}
        & (Join-Path $ready 'runtime\python.exe') -I -B -X utf8 (Join-Path $ready 'install.py') check
        if ($LASTEXITCODE -ne 0) {throw "Existing $name failed verification. Use a fresh release folder."}
        continue
    }
    $source = Assert-BundleFolder "Online\$component\$name"
    & (Join-Path $directory 'Prepare.cmd') unattended
    if ($LASTEXITCODE -ne 0) {throw "Could not prepare $component."}
    if ((Assert-BundleFolder "Online\$component\$name") -ne $source -or
        (Assert-BundleFolder 'Offline') -ne $offline -or [IO.Path]::GetDirectoryName($target) -ne $offline -or
        -not (Test-Path -LiteralPath (Join-Path $source 'runtime\python.exe') -PathType Leaf)) {throw 'Invalid staging layout'}
    # Same-volume atomic rename, no merge, no deletion or overwrite.
    [IO.Directory]::Move($source, $target)
}
Write-Host 'READY. Copy the entire Offline folder to the Windows x64 NVIDIA PC and double-click Install.cmd there.'
