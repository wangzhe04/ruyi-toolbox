# 构建和验证内部离线包

## GitHub 公开发行包

发布时使用 [公开安装器](public/README.md)。不要上传下方内部构建得到的 Motion.zip、gated 目录或安装后的 RuyiMotion。公开安装器只收录插件文件、uv、四个预编译 wheel、上游文档和许可。在联网机器执行 Prepare.cmd 后，目标机只需要 RuyiMotion 目录。

按下文指定的版本准备 upstream、viser、soma 并编译 Viser 客户端，保留 npm ci 的 node_modules 以收集许可。在该构建目录运行以下命令。Python 3.11+ 的打包环境中需安装 PyPI 的 uv 0.12.2。建议使用全新的输出目录，并在发布前审查四个 wheel 和最终 ZIP 的内容。

```powershell
$out = "D:\RuyiPublic"
foreach ($dir in "upstream","viser","soma","$src/../motion-reference") {
    uv build $dir --wheel -p 3.11 -o "$out/wheels"
    if ($LASTEXITCODE) { throw "Wheel build failed" }
}
python "$src/public/build.py" $out
```

仅发布输出目录顶层的 RuyiMotionEngine-1.2.0-Windows-x64.zip 和 SHA256SUMS.txt。测试时在另一目录解压，运行 Prepare.cmd。把 RuyiMotion 复制到新的短路径，按下文隔离注册目录，执行 Register.cmd 和 test_offline.py。无登录、无授权快照时应列出 8 个动作模型。用已获授权的账号运行 Login-HuggingFace.cmd 后再运行 Prepare.cmd，或导入正确的 gated 快照，应列出 9 个。公开版的在线准备和授权测试使用 huggingface-hub 1.26.1，离线运行时保留 Kimodo 依赖的版本。

## 内部个人副本

在联网 Windows x64 机器准备独立空目录。下面的相对路径均在构建目录下解析，`$src` 指当前仓库的 kimodo 子目录的绝对路径。需要 Git、Git LFS、Python 3.11+、uv、Node/npm、hf、带 C++ 和 CMake 的 VS 2022、.NET Framework 4.8 和足够磁盘空间。请使用自己有权使用的模型。此流程只为原授权人生成本地副本，禁止上传包或凭据。

## 上游版本

| 构建目录 | 源 | 提交 |
|---|---|---|
| upstream | https://github.com/nv-tlabs/kimodo | e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954 |
| viser | https://github.com/nv-tlabs/kimodo-viser | 7c82ad8f8640bad9dff8ded5c5eee908eeb08f11 |
| soma | https://github.com/NVlabs/SOMA-X | 01ab5b5c0876058bd27d34b1607d74b2e55e0cf4 |

逐一克隆并签出对应提交。MotionCorrection 构建使用 pybind11 v2.11.1 和 Eigen 3.4.0。将 VS 的 cmake.exe 所在目录加入当前构建进程的 PATH。网络受限时可在本地克隆这两个依赖，在 CMake 配置阶段指定 FETCHCONTENT_SOURCE_DIR_PYBIND11 和 FETCHCONTENT_SOURCE_DIR_EIGEN，生成路径为 upstream/build/temp.win-amd64-cpython-311/Release。

## 打包

以下 PowerShell 片段逐步执行，任一步失败时先排查。使用 3.11.15 的完整可移动解释器副本，避免依赖开发机的 venv 路径。安装包排除指向构建机的命令行启动器。Viser 在构建机上编译前端，目标机只带已编译的资源。

```powershell
uv python install 3.11.15
Copy-Item (Split-Path (uv python find 3.11.15)) runtime -Recurse
Push-Location viser/src/viser/client
npm.cmd ci --legacy-peer-deps --no-audit --no-fund
.\node_modules\.bin\vite.cmd build
Pop-Location
uv build viser --wheel -p 3.11 -o wheels
uv build upstream --wheel -p 3.11 -o wheels
$opt = @('--python','runtime/python.exe','--break-system-packages','--no-deps','--link-mode','copy')
uv pip install @opt -r "$src/requirements-win.txt"
uv pip install @opt 'torch==2.9.1+cu128' --index-url https://download.pytorch.org/whl/cu128
$whl = Get-ChildItem wheels/*.whl | ForEach-Object { $_.FullName }
uv pip install @opt $whl ./soma "$src/../motion-reference"
Copy-Item 'C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Redist/MSVC/*/x64/Microsoft.VC143.CRT/*.dll' runtime
Copy-Item "$src/*.py","$src/models.json" .
python prepare_runtime.py
hf auth login
hf download nvidia/Kimodo-SMPLX-RP-v1 --revision 1419ba56b734c48bbafb41fefa84088ca94583b5 --local-dir gated
python stage_models.py
python stage_models.py --verify
runtime/python.exe -I -X utf8 install.py check
python "$src/package.py" ../RuyiMotionKit
```

构建脚本只按 models.json 白名单收集快照，凭据和下载元数据不入包。每个 LFS 文件按 SHA-256 校验，其余按 Git blob ID 校验。权重也可从同一授权的本地缓存或镜像预先放入 manifest() 列出的路径。Llama 基础权重的镜像元数据和 Meta 的官方四个 SHA-256 在锁文件中分别保留。本次使用 ModelScope 的 LLM-Research/Meta-Llama-3-8B-Instruct 分片并比对 Meta 原值。Torch cp311 Windows CUDA 轮子的 SHA-256 为 `633005a3700e81b5be0df2a7d3c1d48aced23ed927653797a3bd2b144a3aeeb6`。

Viser 的原始 TypeScript 类型检查在 CameraControls.tsx 上报告四处可空按键，使用锁文件和 Vite 输出静态资源后验证浏览器连接。bpy 4.5.3 的 Windows cp311 包内 WHEEL 声明 cp39，uv pip check 会提示平台不匹配。请用真实渲染回归核验当前构建。

## 验证

使用测试用的 RUYI_TOOLBOX_HOME，避免覆盖开发机登记。安装测试要从无模型缓存的新目录执行，使用断网环境或不可达代理，隔离系统 PATH。可先运行 `Setup.exe --quiet`，再在解压后的 RuyiMotion 中运行以下命令。

```powershell
runtime/python.exe -I -X utf8 test_offline.py "$env:RUYI_TOOLBOX_HOME/components/kimodo.json" --full
node "$src/test_workbench.cjs" $workbenchAppSrc $env:RUYI_TOOLBOX_HOME $generatedMotionNpz
runtime/python.exe -I -m unittest discover -s "$src/../motion-reference/tests" -v
```

第一项将通过真正的 stdio 会话生成九个模型的短片、语义评分、多段约束、转换和 Blender 审片。省略 --full 可仅测试默认模型、双候选、路径约束、Blender 和 BVH 回读。第二项从工作台的 app/src 读取真实扫描与动作模块，测试组件开关以及运动文件发布接口，不启动用户会话。三项产生的测试文件留在测试目录。

## 1.2.0 HyperLink 验收

在源码仓库的 kimodo 目录用带依赖的 Python 3.11 运行 `python -m unittest test_hyperlink test_compose test_boundaries`。嵌入式运行库使用 `runtime/python.exe -I -m unittest discover -s "$src" -p test_hyperlink.py`。测试通过临时目录验证幂等并发、输入版本、排队期间替换文件、接缝、来源精度、已交付文件被修改以及四个 MCP 版本的兼容性。旧版作业不追溯补写元数据。

内部和公开打包器均需保留 `motion_hyperlink.py`。在隔离目录运行上述离线黑盒测试，检查生成任务中的候选及审片角色，再核对拼接任务 `rlink.timeline.ranges` 的双来源区间、`rlink.seams` 的峰值帧对和 `rlink.checks` 中的 UE 待验收项。该检查不执行 UE 导入脚本。

## 1.1.0 拼接与 UE 验收

- 在装有依赖的 Python 3.11 中运行 `python kimodo/test_compose.py` 和 `python kimodo/test_boundaries.py`。准备器测试 `python kimodo/public/test_prepare.py` 使用 huggingface-hub 1.26.1 和 httpx。测试覆盖短片段、旋转跨半圈和整圈、远离原点的坐标、重采样、跨骨架组合、受限路径、下载中断与登记预检。
- 未安装 NVIDIA 显卡的联网电脑只需准备目录。测试可在新的 PowerShell 进程设置 `$env:CUDA_VISIBLE_DEVICES='-1'` 后运行 Prepare.cmd，检查 READY 和模型数量。在另一进程将 RuyiMotion 复制到独立目录并隔离注册、HF_HOME 和代理，执行 Register.cmd 及上面的黑盒测试。默认会将两个 60 帧的候选重叠 12 帧，生成 108 帧 SOMA 77、完整骨架 Blender 工程、FBX 及 UE 导入文件。
- UE 测试使用临时 UE 5.5 工程，启用 Python Script Plugin、Editor Scripting Utilities，项目内需具备标准第三人称模板的 Manny 和 Quinn 完整骨架网格。设置 RUYI_UE_TEST_PACKET 指向上一步生成的可信 motion.ue.json 绝对路径。通过 UnrealEditor-Cmd.exe 的 `-run=pythonscript -script=<test_unreal.py绝对路径> -unattended -nullrhi` 运行，首次新建动画资产，第二次设置 RUYI_UE_RELOAD=1 重新加载。两次都应打印两个 UE_TEST 结果。此测试验证骨架、时长、位移和 IK 对齐，不替代最终角色的视觉审片。
