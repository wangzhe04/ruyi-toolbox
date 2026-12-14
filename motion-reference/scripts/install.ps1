param([switch]$Register)
$PythonVersion = "3.11"
$ErrorActionPreference = "Stop"
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $python = ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) {
        uv venv --python $PythonVersion .venv
        if ($LASTEXITCODE) { throw "Python 3.11 venv failed" }
    }
    uv pip install --python $python -e .
    if ($LASTEXITCODE) { throw "Installation failed" }
    $action = if ($Register) { "register" } else { "selfcheck" }
    & $python -I -m ruyi_motion_reference $action
    if ($LASTEXITCODE) { throw "Worker check failed" }
} finally {
    Pop-Location
}
