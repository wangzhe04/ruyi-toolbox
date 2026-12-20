# HyperLink 本地计算与模型生命周期

**中文** · [English](11-ruyi-compute_EN.md)

Motion Engine 1.2 和 ASR shim 0.2 通过 `ruyi.compute.v1` 在当前用户下共享一条先来先服务的加速器队列。无常驻调度服务。旧版工具仍可运行，只有支持这一机制的进程参与互斥。工作台自身的资源调度继续负责 Agent 之间的冲突，实际装载模型前，组件在自己的进程中取得设备使用权。因此工作台停止等待后，仍在推理的异步动作任务继续持有设备。

## 查看与控制

- `kimodo_info.compute` 和 ASR 的 `GET /health` 响应中的 `compute` 显示 `state`（idle、busy 或 unavailable）、`owner`（motion、editor 或 asr）、等待数及按角色的分布。不为了查状态加载 torch。ASR 额外报告 `handoffCount` 及当前模型的预检摘要。
- `kimodo_generate`、`kimodo_score` 默认自动选择设备。显式 `device: "cpu"` 跳过 GPU 队列并限制此工作进程使用 CPU。`device: "cuda"` 要求有可用 CUDA，且显存足够。结果中的 `compute` 报告 `device`、`waitedMs`、`encoder` 和预检。排队或推理期间仍可通过 `kimodo_cancel` 申请取消。等待中的作业会撤销票据，已经开始执行的作业在下一个进度检查点取消。单个 studio 内仍按已有 worker 锁串行，等待本地 worker 的任务未进入设备队列。
- 编辑器持有加速器直到退出。ASR 在有其他人排队时主动释放空闲模型。转写中先完成当前请求，再释放。下一次请求按需重新加载。保留 `POST /v1/unload` 手动释放，以及原有空闲计时器。空闲时长为 0 仅关闭定时卸载，仍会主动让位。
- 进程终止会由操作系统释放文件锁，下一个参与者清理失效票据。等待超时不会夺走活跃进程持有的设备，也不会结束任何外部进程。

## 可选本地设置

| 环境变量 | 默认值 | 含义 |
|---|---|---|
| RUYI_COMPUTE_HOME | `~/.ruyi-toolbox/compute-v1` | 私有本地目录绝对路径。参与者须一致。目录仅含空的注册锁及随机票据文件，不保存音视频、提示词、模型名、项目路径或令牌 |
| RUYI_GPU_WAIT_SEC | 300 | 动作与编辑器等待上限，0–1800 秒。超时后报告忙碌，CPU 需用户明确选择 |
| RUYI_ASR_GPU_WAIT_SEC | 10 | ASR 等待上限，0–300 秒。超时、队列不可用或显存不足时降到 CPU |
| RUYI_GPU_RESERVE_MIB | 512 | 估算外额外保留的显存，0–65536 MiB |
| RUYI_MOTION_ESTIMATE_MIB | 生成 2048，评分 1536 | 按工作负载调整估计值，1–65536 MiB。选择 GPU 文本编码时额外估计 16384 MiB |

预检在获得设备后读取当前 CUDA 可用显存。在无检查结果时不声称验证通过。ASR 沿用模型挑选策略估算 0.6B 为 2200 MiB，1.7B 为 4800 MiB，float32 加倍。阈值为估算值，不能保证任意输入都不会超出内存。运行中的其他软件也可以申请显存。关闭缓存后 CUDA 上下文本身仍可能占用少量显存。

一台机器按用户使用一个队列，最多 64 张票据。使用本地支持操作系统文件锁的文件系统。多显卡使用保守串行策略。CPU 不进入队列，上游手动 CLI、其他用户、独立第三方程序和不使用 CUDA 接口的加速器不受其约束。未实现任意模型跨进程换页或在推理中途迁移。

两个独立安装包各带同一份仅依赖标准库的 `ruyi_compute.py`。更新时同步两份，设置 `RUYI_MOTION_SOURCE` 为动作引擎源码目录可检查两份是否一致。`asr-shim/tests/test_compute.py` 检查进程崩溃、撤票、ASR 让位等行为。
