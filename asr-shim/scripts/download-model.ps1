#Requires -Version 5.1
<#
.SYNOPSIS
  把 Qwen3-ASR 模型下到 asr-shim\models\ 下，然后向如意登记本组件。

.DESCRIPTION
  缺省走 ModelScope（魔搭，大陆直连快）；-Source hf 走 HuggingFace，并尊重已设的
  HF_ENDPOINT 镜像（例如 https://hf-mirror.com）。

  注意下的是【带 -hf 后缀】的那一份仓库（Qwen/Qwen3-ASR-0.6B-hf）：原生 transformers
  只认它；不带 -hf 的那份 config 是 thinker 嵌套结构，是给官方 qwen-asr 包用的。
  依据见 docs\backend-notes.md。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1 -Model qwen3-asr-1.7b -Source hf
#>
[CmdletBinding()]
param(
    [ValidateSet("qwen3-asr-0.6b", "qwen3-asr-1.7b")]
    [string]$Model = "qwen3-asr-0.6b",
    [ValidateSet("modelscope", "hf")]
    [string]$Source = "modelscope",
    [string]$Dest = "",
    [switch]$NoRegister
)

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$py = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "还没建虚拟环境。先跑：" -ForegroundColor Red
    Write-Host ("  powershell -ExecutionPolicy Bypass -File " + (Join-Path $here "install.ps1"))
    exit 1
}

$repoMap = @{
    "qwen3-asr-0.6b" = "Qwen/Qwen3-ASR-0.6B-hf"
    "qwen3-asr-1.7b" = "Qwen/Qwen3-ASR-1.7B-hf"
}
$repo = $repoMap[$Model]
$leaf = $repo.Split("/")[-1]

if ([string]::IsNullOrWhiteSpace($Dest)) {
    $Dest = Join-Path $root ("models\" + $leaf)
}
$Dest = [System.IO.Path]::GetFullPath($Dest)

Write-Host ("模型：" + $repo)
Write-Host ("来源：" + $Source)
Write-Host ("落地：" + $Dest)
Write-Host "0.6B 约 1.5 GB，1.7B 更大；第一次会下一会儿。"
Write-Host ""

function Assert-PlainPath([string]$Path) {
    $folder = [IO.Path]::GetFullPath($Path)
    $parent = [IO.Path]::GetDirectoryName($folder)
    if ($parent -and $folder -ne $root) { Assert-PlainPath $parent }
    try { $attributes = [IO.File]::GetAttributes($folder) }
    catch [IO.FileNotFoundException] { return }
    catch [IO.DirectoryNotFoundException] { return }
    if ($attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw ("路径包含链接或挂载点，已保留 / Link or mount kept: " + $folder)
    }
}

Assert-PlainPath $Dest
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Dest) | Out-Null

# 只挪开模型清单中已知的空文件，用户自己的文件留在原处。
if (Test-Path -LiteralPath $Dest) {
    Get-ChildItem -LiteralPath $Dest -File |
        Where-Object { $_.Length -eq 0 -and $_.Name -match '^(model(-\d+-of-\d+)?\.safetensors|pytorch_model\.bin|(config|tokenizer|tokenizer_config|processor_config)\.json)$' } |
        ForEach-Object {
            Assert-PlainPath $_.FullName
            [IO.File]::Move($_.FullName, $_.FullName + ".empty-" + [guid]::NewGuid().ToString("N"))
        }
}

if ($Source -eq "modelscope") {
    & $py -c "import modelscope" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "没装 modelscope。装一下：" -ForegroundColor Red
        Write-Host ("  uv pip install --python " + $py + " modelscope")
        Write-Host "或者改用 -Source hf。"
        exit 1
    }
    & $py -m modelscope.cli.cli download --model $repo --local_dir $Dest
    if ($LASTEXITCODE -ne 0) {
        Write-Host "从魔搭下载失败。可以改用 -Source hf 再试。" -ForegroundColor Red
        exit 1
    }
}
else {
    if ([string]::IsNullOrWhiteSpace($env:HF_ENDPOINT)) {
        Write-Host "提示：大陆直连 huggingface.co 常常不通。可以先设镜像再跑本脚本：" -ForegroundColor Yellow
        Write-Host '  $env:HF_ENDPOINT = "https://hf-mirror.com"'
    }
    else {
        Write-Host ("HF_ENDPOINT = " + $env:HF_ENDPOINT)
    }
    $code = @"
import sys
from huggingface_hub import snapshot_download
p = snapshot_download(repo_id=sys.argv[1], local_dir=sys.argv[2])
print(p)
"@
    & $py -c $code $repo $Dest
    if ($LASTEXITCODE -ne 0) {
        Write-Host "从 HuggingFace 下载失败。设个镜像（HF_ENDPOINT）或改用 -Source modelscope。" -ForegroundColor Red
        exit 1
    }
}

# 「下全了没有」与 register 自检同一口径（ruyi_asr_shim.registry.model_dir_problems）：config.json 在、权重个个非零字节、
# 没有下载器没收尾的 *.incomplete、分片索引（*.index.json）列的分片齐全。只查 config.json 会把下载中断的半截当成下好了。
$checkCode = @'
import sys
from ruyi_asr_shim.registry import model_dir_problems
problems = model_dir_problems(sys.argv[1])
for p in problems:
    print('  - ' + p)
sys.exit(1 if problems else 0)
'@
& $py -c $checkCode $Dest
if ($LASTEXITCODE -ne 0) {
    Write-Host ("下完了，但 " + $Dest + " 里的模型没下全（见上面）。再跑一次本脚本会续传、补齐。") -ForegroundColor Red
    exit 1
}
Write-Host ""
Write-Host ("模型就位：" + $Dest) -ForegroundColor Green

$modelsRoot = Split-Path -Parent $Dest
if ($NoRegister) {
    Write-Host "-NoRegister：跳过登记。要让如意自动接入，手动跑："
    Write-Host ("  " + $py + " -m ruyi_asr_shim register --model auto --models-root """ + $modelsRoot + """")
    exit 0
}

# 登记成 auto：models 目录里每份装好的尺寸（0.6B / 1.7B）都列进登记文件，如意的语音设置里逐份可选；
# auto 缺省用最省显存的那份（0.6B）。再下一份新尺寸要重跑本脚本（重新登记才会列进去）。
# 想钉死某一份：register --model-dir <目录> --model <名>。
Write-Host ""
Write-Host "==> 向如意登记本组件（auto 先用 0.6B；装了 1.7B 的话在如意语音设置里可选）" -ForegroundColor Cyan
& $py -m ruyi_asr_shim register --model auto --models-root $modelsRoot
if ($LASTEXITCODE -ne 0) {
    Write-Host "登记没成（见上面的原因）。服务本身仍然可以手动起：scripts\start.ps1" -ForegroundColor Yellow
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "好了。如意下次启动就会自动发现并拉起它。" -ForegroundColor Green
Write-Host "想自己先起来看看：powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1"
exit 0
