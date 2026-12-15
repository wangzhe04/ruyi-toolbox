# 构建和验证内部离线包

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
