# Ruyi ASR 0.2.4 · Windows x64

**中文** · [English](https://github.com/wangzhe04/ruyi-toolbox/blob/main/asr-shim/public/README_EN.md)

在能联网的 Windows x64 机器准备，AMD 显卡和无显卡均可。目标机可断网，优先使用可用的 NVIDIA CUDA，必要时使用 CPU。建议准备机预留 18 GB、离线机预留 9 GB，使用 NTFS 或 exFAT 移动盘。

1. 解压到较短的本地路径，双击 `Prepare.cmd`。首次下载约 5 GB。等到出现 READY 后，复制整个 `RuyiASR` 文件夹。无需转移 tools、登录凭据、缓存或开发机 Python。要在联网机直接准备并登记，可以双击 `Install.cmd`。
2. 在离线机把 `RuyiASR` 放到固定位置，然后双击 `Register.cmd`。如出现缺少运行库的提示，先运行文件夹内的 `VC_redist.x64.exe`。请自行装好兼容 CUDA 12.8 的 NVIDIA 驱动。重新打开工作台，在语音设置中选择本机 Qwen3-ASR。
3. `Check.cmd` 离线检查模型 SHA-256、依赖和处理器。移动后在新位置重新登记。`Unregister.cmd` 移除这份登记并保留本地文件。多份安装共用同一个组件 ID，登记会替换当前用户的旧版 ASR 登记。

公开 ZIP 仅含引导器、固定依赖清单及源码。准备过程从 Python/uv、PyPI、PyTorch、微软和 [Qwen 官方仓库](https://huggingface.co/Qwen/Qwen3-ASR-0.6B-hf) 获取运行时及权重。版本与权重摘要见 requirements-win.txt、model.json。无需 Hugging Face 账号。Python、uv、PyTorch、Qwen 及各依赖沿用各自许可。

如已通过 Motion Engine 准备相同的 torch-2.9.1+cu128-cp311-cp311-win_amd64.whl，可把 `RUYI_TORCH_WHEEL` 指向该文件，安装前会核对固定 SHA-256。内部自动化可调用 `Prepare.cmd unattended`、`RuyiASR\Register.cmd unattended`。

与新版 Motion Engine 共用本机 GPU 队列。ASR 在首条请求时加载，闲置 600 秒后卸载。排队中的动作任务可让空闲 ASR 提前释放模型。默认等待 GPU 10 秒，显存不足、排队超时或无 GPU 时可使用 CPU。手动释放使用服务原有的 `POST /v1/unload`。本地服务仅监听 127.0.0.1，音频不随任务记录存储。
