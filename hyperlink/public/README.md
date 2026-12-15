# 如意 Ruyi HyperLink 1.0.0 · Windows x64

这份发行包包含集成 HyperLink 的如意工作台 Full、Motion Engine 1.2.0 和 ASR 0.2.0 的准备程序。工作台基于 3.1 Preview 2 的媒体分支，使用本发行包中的工作台才能获得完整的项目功能。已有的 MCP 客户端仍可使用动作工具。

## 在联网电脑准备

1. 解压到新的短路径，例如 `D:\RL`。准备机可以是 AMD 电脑。优先使用 NTFS，预留至少 85 GB。请先阅读 `Online\Motion\RuyiMotion\NOTICE.md`、`Online\Motion\README.md` 和 `Online\ASR\README.md`。
2. 如需 SMPL-X，先用已获许可的 Hugging Face 账号运行根目录 `Login-HuggingFace.cmd`。已在该电脑登录 HF CLI 的同一 Windows 用户可直接继续。浏览器登录不会自动登录命令行。SMPL-X 权重仅限许可范围内的内部非商用研究。
3. 双击根目录 `Prepare.cmd`。它先准备 Motion，再复用校验过的 CUDA 安装文件准备 ASR。初次准备约需下载 35 GB，网络中断后可重试。没有 SMPL-X 权限时仍可使用其余八个动作模型。需要第九个模型时请确认 Motion 显示 `SMPL-X included`，完成后应看到总的 READY 提示。
4. 将整个 `Offline` 文件夹复制到移动盘。目录应包含 Workbench、RuyiMotion、RuyiASR 和 Install.cmd。勿拷贝 Online、HF 登录缓存或已授权工程配置。准备好的目录仅供授权用户在许可范围内使用，请勿公开再分发。

## 在离线 NVIDIA 电脑安装

1. 将 Offline 完整复制到本机短路径，例如 `D:\RL`。建议 Windows x64、32 GB 以上内存、支持 CUDA 12.8 的 NVIDIA 驱动，预留 60 GB 以上。若缺微软运行库，先安装 RuyiMotion 内随附的 `VC_redist.x64.exe`。
2. 关闭如意，双击 `Install.cmd`，等待模型摘要验证和注册。已有活动 Motion 副本时先在旧目录运行 Unregister.cmd。ASR 会更新当前用户的同名登记。移动安装目录后需重新登记。卸载时分别运行两个组件的 Unregister.cmd。
3. 运行 `Workbench\Start-Workbench.cmd`。启用 Toolbox 自动发现，在会话中允许 toolbox-kimodo，在语音设置中选择本机 ASR。对话、视觉模型和 UE、Godot 编辑器由用户自行配置。离线使用时请选择支持工具调用的本地模型。Motion 的文本编码器和 ASR 权重在准备阶段获取，不能代替工作台的对话模型。
4. 在固定项目目录工作。工程写入另需在本地授权。打开 `RuyiMotion\EDITORS.md`，仅对可信工程和编辑器授予写权限。Blender 使用随附 bpy。UE5 适配 Manny/Quinn，Godot 4 生成含骨架及动画播放器的场景。新建产物并在另一个进程回读，不覆盖用户原动画。

## 可以直接发给 Agent

> 先查询 HyperLink 能力和 Kimodo 模型。生成两段两秒的 SOMA 动作，用十二帧过渡拼成 108 帧。检查接缝、根骨位移与脚部接触证据。先不要导入游戏引擎。

> 把配音、转写、字幕和预览视频加入 shot1 时间轴，在第 1.7 秒打点。只读第 1.6 到 2 秒的时间轴，优先检查接缝，列出实际查看的帧。

> 查看第一段动作的下游依赖。只重做第 15 至 44 帧的挥手，最多试两次，核对其他帧未改变。重算受影响的拼接版本，确认后再更新当前选择。

原生视频将包含原始音轨和容器信息。只有明确允许该模型接收原文件时，才在设置中将对应模型的“视频输入”设为“启用”。只需画面时使用本地自适应取帧。开启工作数据加密或隐私限制时，工作台不会启用明文项目历史。自动数值检查不代替人工审片，ASR 时间点精确到解码窗口。GPU 调度覆盖参与协议的本地进程。

完整说明见 Offline 下的 docs 目录。运行中的组件支持以往的 MCP 与 HTTP 使用方式。需要关闭工作台增强记录时，可设置 `RUYI_HYPERLINK=0` 后重新启动。
