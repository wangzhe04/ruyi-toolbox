# Ruyi HyperLink 1.0.0

- [下载 Windows x64 一体包](https://github.com/wangzhe04/ruyi-toolbox/releases/tag/hyperlink-v1.0.0)
- [联网准备和离线安装](public/README.md)
- [协议与兼容说明](../docs/10-ruyi-hyperlink.md)
- [工作台调用示例](https://github.com/wangzhe04/ruyi-workbench-oss/blob/hyperlink-v1.0.0/docs/architecture/ruyi-hyperlink.md)

## 复现发行构建

1. 在两个仓库分别检出同名标签。按 [Motion 构建文档](../kimodo/BUILD.md) 生成公开 ZIP。用 `python asr-shim/public/build.py D:\release` 生成独立的 ASR 公开 ZIP。构建脚本依赖 uv 0.12.2 的 Windows x64 PyPI 发行。
2. 在工作台运行 `node ruyi-workbench/app/build.js --check`，使用仓库锁定的 Windows x64 Node 24.14.0、MinGW-w64、通过校验的 ACC 离线目录及对应源码、EmbeddingGemma CPU Q4 配置。运行 `ruyi-workbench/tools/package-offline.ps1`，传入 `-IncludeAcc -Variant full -AccOfflineSource <ACC> -MediaSourcesRoot <sources> -Gemma2Profile <profile>`。检查源码、运行时、许可和产物完整性。
3. 回到本仓库，用以下命令将三个公开包合并为一次下载。禁止将任何已运行 Prepare 的目录、加密凭据、用户项目或受限权重作为发行输入。

```powershell
$wb = 'D:\build\ruyi-workbench-oss'
python hyperlink/public/build.py D:\release "$wb\ruyi-workbench\dist\Ruyi-full.zip" D:\release\RuyiMotionEngine-1.2.0-Windows-x64.zip D:\release\RuyiASR-0.2.0-Windows-x64.zip $wb
```

如需非交互验收，使用 `Prepare.cmd unattended`，准备完复制整个 Offline 目录到空路径，在同一 PowerShell 进程中将 `$env:RUYI_TOOLBOX_HOME` 设为测试用的空目录，再将 `$env:RUYI_TOOLBOX_COMPONENTS_DIR` 设为 `Join-Path $env:RUYI_TOOLBOX_HOME components`。前者指定工作台和 Motion 的根目录，后者指定 ASR 的登记目录。两者同时设置后运行 `Install.cmd unattended`。确认三个组件登记均指向新目录。在工作台运行 `dev-harness/ruyi-hyperlink.e2e.js`，附加参数为登记根目录、两个候选的作业 ID 和对第一个候选做局部替换后得到的作业 ID。该测试会在指定引擎新建拼接作业。编辑器测试另需可信的一次性工程。
