# 如意动作工作室 · NVIDIA Kimodo

通过如意工作台的 Toolbox 登记接入，支持按会话选择 MCP。生成与审片都是本地任务。编辑器、命令行和 MCP 共用一套模型。工作台、Agent 的聊天模型与显卡驱动由目标机提供。本包内的 Llama 3 用于动作文本编码，不能替代工作台的对话服务。

## Windows x64 断网安装

1. 请先阅读 [NOTICE.md](NOTICE.md)。这是含受限 SMPL-X 权重的个人内部研究包，不得分发。将整个安装目录放在 NTFS 或 exFAT 磁盘的短路径下，例如 D:\MotionKit。保留 Setup.exe 和 Motion.zip 并排，**无需解压**。连同压缩包建议预留 80 GB 空间。
2. 双击 Setup.exe。程序验证压缩包 SHA-256，在同级 RuyiMotion 下展开文件，自检并为当前用户登记。无需安装 Python、Git、Node、Blender、CUDA Toolkit 或下载模型。需要 Windows 10/11 x64、.NET Framework 4.8、支持 AVX 的 CPU，建议至少 32 GB 内存、NVIDIA 显卡和兼容 CUDA 12.8 的驱动。首次解压文件多，请等控制台提示完成。
3. 重启如意工作台，在扩展组件里确认 Kimodo 已启用。若会话限制了 MCP，请选中 toolbox-kimodo。需要离线对话时，另在工作台中选用已经部署好的本地对话模型。若未安装工作台，仍可使用 Editor.cmd 和下方手动命令。
4. 可以直接对 Agent 说「用 Kimodo 生成两个候选，先向前走两秒，再停下挥手两秒。按文字匹配度排序，把更合适的动作做成 Blender 工程和对比视频，给我完整文件路径。」建议让 Agent 把动作改写成英文短句，保留左右侧、速度和时长。中文原文可留作审片说明。

默认在 CPU 上运行 LLM2Vec，在 GPU 上运行扩散模型。无 CUDA 时会尝试 CPU，速度和内存需求可能较高。显存充足时可将环境变量 RUYI_KIMODO_ENCODER 设为 cuda 后重启。32 GB 内存机器建议分开使用时间轴和 Agent 生成，完成后关闭编辑器。模型进程按任务退出。

## 给 Agent 的调用约定

先调用 `kimodo_info` 获取工作目录、可用模型、历史任务和输入文件。外部素材放入该目录的 inbox，MCP 参数只接受依据此目录的相对路径，使用正斜杠。每次操作写入独立的 jobs/<id>。不接受任意命令、工作区外路径或指定覆盖输出。要配合工作台的文件工具，可把 studio 选为工作区。

| 工具 | 用法 |
|---|---|
| kimodo_generate | 生成一段或多段，支持多候选、种子、去噪步数、过渡帧、起始朝向、独立文字与约束引导、足滑校正和标准 T 姿态 BVH。G1 遵循官方默认关闭后处理。 |
| kimodo_status | 传 id 和可选 wait（0–15 秒），直到 done、failed 或 cancelled。结果 files 相对工作目录，失败详情见任务内 log.txt。 |
| kimodo_cancel | 请求取消，等待当前加载、推理步或渲染子进程完成。保留已写出的文件。 |
| kimodo_score | 传 text 和 motions（SOMA NPZ 路径数组），用 TMR 返回余弦相似度降序，辅助筛选，不代表动作质量。 |
| kimodo_convert | 传 source 和 to，在 kimodo NPZ 与 soma-bvh、g1-csv、amass 之间按同一骨架双向转换。支持帧率、上下轴、MuJoCo 零位、标准 T 姿态。 |
| kimodo_review | 传 source，可用视频、NPZ 或 motion.json。可指定开始秒、时长、帧率、骨架比例和拟合轮次。最多 240 帧，沿用 motion-reference 的单人姿态和 3600 帧输入限制。 |

生成示例，30 fps，单位米，Y 向上。可在 constraints 中传官方约束对象数组，也可用 constraintFile 引用时间轴导出的 JSON。连续每帧填入坐标就是密集路径。单段 1–10 秒，首选 2–10 秒。引导 regular 传一个权重，separated 传文字和约束两个权重，nocfg 不传。

```json
{
  "model": "Kimodo-SOMA-RP-v1.2",
  "segments": [{"text":"A person walks forward.","seconds":2},{"text":"The person stops and waves.","seconds":2}],
  "constraints": [{"type":"root2d","frame_indices":[0,59,119],"smooth_root_2d":[[0,0],[0,2],[0,2]]}],
  "samples": 2, "seed": 42, "steps": 100, "guidance": "separated", "weights": [2,2], "review": true
}
```

可添加 `"pins": [{"source":"jobs/<id>/01/motion.npz","type":"fullbody","frames":[0,59],"targetFrames":[0,119]}]` 做关键帧插值。type 还可以是 left-hand、right-hand、left-foot、right-foot。需要任意组合时在 constraints 中使用官方 end-effector 结构和 joint_names。约束帧从零开始。保存的是模型估计的姿态和位置，需检查接触和滑步。

每个候选目录含 motion.npz、meta.json、constraints.json，SOMA 另有 BVH，G1 有 MuJoCo qpos CSV，SMPL-X 有 AMASS NPZ。review 生成首个样本前 8 秒的 animation.blend、review.mp4、motion.json 和 report.json，其余样本或时间段可另调 kimodo_review。角色绑定细节见仓库 motion-reference 说明，包内也提供 blender_import.py。

## 如意工作区与复用

将安装目录下的 studio 设为当前工作区后，审片的四个文件会保存在 motions/<id>，正好对应如意原生 motion_search 的默认搜索目录。使用支持动作工具的工作台时，Agent 可用 motion_search 按描述检索，再用 motion_build 读取匹配的 motion.json，写到新的工作区目录。工作台自身的读写授权、变更记录和隐私检查适用于原生工具。MCP 直出的文件仅在插件目录下管理。

## 时间轴与维护

双击 Editor.cmd，启动后浏览器打开 http://127.0.0.1:7860/ 。需要保持控制台打开，用完按 Ctrl+C。Examples 中可载入匹配当前模型的已完成任务，刷新页面重读列表。可编辑姿态、手脚、根轨迹及多段提示，生成并导出。未提供单独授权的人体网格时 SMPL-X 显示骨架。已有授权的用户可把去发髻版 SMPLX_NEUTRAL.npz 放在 runtime/Lib/site-packages/kimodo/assets/skeletons/smplx22/ 后重开。

- Check.cmd 运行离线自检。组件登记位于 %USERPROFILE%\.ruyi-toolbox\components 或 RUYI_TOOLBOX_HOME 指定位置。程序保留已有的独立 motion-reference 登记。
- Unregister.cmd 仅移除本副本的登记，项目和模型保持原样。移动前先注销，移动后运行 Register.cmd。若安装失败，检查路径、磁盘、驱动及错误提示。已解压完成时可修复后运行 Register.cmd。
- 原生 CLI 可在 RuyiMotion 中调用 `runtime\python.exe -I -X utf8 plugin.py cli generate --help`，也可换成 motion_convert、run_text_encoder_server 或 benchmark 目录中的五个脚本名（去掉 .py）。评测步骤见 docs/source/benchmark，数据集需按独立许可准备。Agent 的局部评分无需评测集。
- 这套工具生成运动学动画，未做真实设备控制验证。生成内容可能存在穿模、碰撞、足滑和动作偏差。

构建者请参阅仓库中的 BUILD.md。
