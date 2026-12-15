# 如意动作引擎 · Ruyi Motion Engine 1.2.0

通过如意工作台的 Toolbox 登记接入，支持按会话选择 MCP。生成与审片都是本地任务。编辑器、命令行和 MCP 共用一套模型。工作台、Agent 的聊天模型与显卡驱动由目标机提供。本包内的 Llama 3 用于动作文本编码，不能替代工作台的对话服务。

## Windows x64 断网安装

公开版请使用 [Windows 安装指南](public/README.md) 完成联网准备。以下 Setup.exe 步骤仅适用于个人已授权的整包副本。

1. 请先阅读 [NOTICE.md](NOTICE.md)。这是含受限 SMPL-X 权重的个人内部研究包，不得分发。将整个安装目录放在 NTFS 或 exFAT 磁盘的短路径下，例如 D:\MotionKit。保留 Setup.exe 和 Motion.zip 并排，**无需解压**。连同压缩包建议预留 80 GB 空间。
2. 双击 Setup.exe。程序验证压缩包 SHA-256，在同级 RuyiMotion 下展开文件，自检并为当前用户登记。无需安装 Python、Git、Node、Blender、CUDA Toolkit 或下载模型。需要 Windows 10/11 x64、.NET Framework 4.8、支持 AVX 的 CPU，建议至少 32 GB 内存、NVIDIA 显卡和兼容 CUDA 12.8 的驱动。首次解压文件多，请等控制台提示完成。
3. 重启如意工作台，在扩展组件里确认如意动作引擎已启用。若会话限制了 MCP，请选中 toolbox-kimodo。需要离线对话时，另在工作台中选用已经部署好的本地对话模型。若未安装工作台，仍可使用 Editor.cmd 和下方手动命令。
4. 可以直接对 Agent 说「用 Kimodo 生成两个候选，先向前走两秒，再停下挥手两秒。按文字匹配度排序，把更合适的动作做成 Blender 工程和对比视频，给我完整文件路径。」建议让 Agent 把动作改写成英文短句，保留左右侧、速度和时长。中文原文可留作审片说明。

默认在 CPU 上运行 LLM2Vec，在 GPU 上运行扩散模型。无 CUDA 时会尝试 CPU，速度和内存需求可能较高。显存充足时可将环境变量 RUYI_KIMODO_ENCODER 设为 cuda 后重启。32 GB 内存机器建议分开使用时间轴和 Agent 生成，完成后关闭编辑器。模型进程按任务退出。

生成、评分和内置编辑器与 ASR 0.2.0 共用当前用户的 GPU 队列。用 `kimodo_info.compute` 查看占用角色和排队情况，`kimodo_status` 的结果含实际设备、等待时间及加载前显存估算。可在 `kimodo_generate` 或 `kimodo_score` 传 `device` 为 `auto`、`cpu` 或 `cuda`。默认保留 512 MiB，显存不足会先将可选的 GPU 文本编码切到 CPU。仍不足则在加载前停止，需释放显存或明确用 CPU。内置编辑器持有 GPU 直到关闭。已有作业可用 `kimodo_cancel` 协作式取消。手动运行上游 CLI 和外部程序不参与队列。

## 全骨骼拼接、Blender 和 Unreal Engine

直接对 Agent 说「用 motion_compose 拼接我选的两段原始动作，重叠 12 帧，保留根运动，给我完整骨架 Blender 工程和 UE5 导入文件。」先用 kimodo_info 确认 studio 目录。将外部输入放到 studio/inbox，或直接用 kimodo_generate 返回的 jobs/<id>/01/motion.npz。拼接发生在动作文件之间，不需要重新跑生成模型。

```json
{
  "clips": [
    {"source": "inbox/walk.npz", "startFrame": 0, "endFrame": 60},
    {"source": "inbox/turn.npz", "startFrame": 5, "endFrame": 65, "blendFrames": 12}
  ],
  "alignHeading": true,
  "stabilizeFeet": true,
  "rootMotion": "travel",
  "unreal": true,
  "blender": true
}
```

- 一个片段直接导出，最多 24 段。帧号从零开始，endFrame 不包含在内。NPZ 默认 30 fps，可用 sourceFps 覆盖。先按源帧裁切，再重采样到 30 fps。拼接后最多 3600 帧。示例输出 108 帧。blendFrames 可全局设置或由后一个片段覆盖，取 3–120 帧且短于相邻两段。同一段的两个过渡不能重叠。默认取不超过 12 帧的半段长度，极短片段最少需要 4 帧才能参与拼接。
- 自动对齐水平位置和朝向，以四元数等价的连续轴角插值混合逐关节旋转。可关闭 alignHeading 保留原朝向。stabilizeFeet 对接缝附近可能着地的脚做有限的根轨迹修正，仍需检查脚滑、穿地和不同接触相位。原始输入不会改写。
- 同一骨架保留全部关节。混合人体骨架时统一到 SOMA 77，按参考骨长和方向重定向，手脚末端可能偏移。SMPL-X 22、SOMA 30 无法补回不存在的手指细节。G1 34 只能与 G1 拼接，默认跳过 UE。BVH、AMASS、G1 CSV 先用 kimodo_convert 转成 Kimodo NPZ。视频可先用 kimodo_review 提取 motion.json，再作为片段输入；15 点轨迹只能估算身体姿态，无法恢复真实手指和轴向扭转。
- motion.npz 保存骨骼旋转、位置、接触和朝向，可再次拼接。edit.json 记录来源、裁切和接缝数据。full.blend 和 source.fbx 为带动画的完整源骨架，不含人物网格。用 Blender 回读 FBX 时将 Animation Offset 设为 0。原有 kimodo_review 仍生成 15 点代理对比片，便于快速审片。

### UE 5.5 导入

1. 在项目中启用 Python Editor Script Plugin 和 Editor Scripting Utilities 并重启。准备项目自己的 UE5 Manny 或 Quinn 兼容 Skeletal Mesh。安装包不携带 Epic 角色资产。
2. 保持同一任务的 Import_Ruyi.py 和 motion.ue.json 相邻。在内容浏览器选中一个 Skeletal Mesh，通过编辑器的 Execute Python Script 运行自己刚生成的 Import_Ruyi.py。只执行可信脚本。脚本根据选中网格的参考姿势创建新的 Animation Sequence，保存在 /Game/RuyiMotion，不覆盖已有资产。请勿将 source.fbx 强制绑定到现有 Manny 骨架。
3. rootMotion 参数仅影响 UE。travel 将水平位移和相对朝向写到 root 并启用 Root Motion，inPlace 去除水平位移、保留身体转向，pelvis 将移动留在骨盆。手脚 IK 跟随对应关节，部分扭转骨按骨长位置分摊旋转。完整 SOMA 输入可映射手指和掌骨。未提供的细节骨沿用目标参考姿势。自定义控制器、面部表情及 MetaHuman 专用骨架未做适配。


## 给 Agent 的调用约定

### Ruyi HyperLink v1

原有八个 MCP 工具、相对路径、组件登记和 JSON 文本响应保持兼容。协商到 MCP 2025-06-18 或 2025-11-25 时，成功调用会同时返回 `structuredContent`。通过 `kimodo_info.rlink` 的 `schema=ruyi.hyperlink.v1`、`profile=motion` 及 `capabilities` 判断可用功能。旧引擎或旧作业可能没有此字段。

新增 `motion_editor_inspect` 和 `motion_editor_import`。可在本地授权的 UE5、Godot 4、Blender 工程里新建动作资产，独立进程回读后核验姿态。[工程授权、导入和验收](EDITORS.md)包含离线命令与适用范围。

提交生成、转换、评分、审片或拼接时可传下面两个可选参数。

- `idempotencyKey` 是每次新操作唯一的 32 位小写十六进制随机串。网络或进程中断后，重试相同请求时保留该键，切勿在修改参数后复用。作业 ID 为对 UTF-8 的 `ruyi.hyperlink.v1/motion/` 与键拼接后取 SHA-256 十六进制摘要的前 32 位。只要对应作业目录仍在，重复提交只读原任务状态。若原提交状态未知，请核对目录再决定下一步。普通旧请求仍使用随机作业 ID。
- `expectedSources` 是以本次实际引用的文件路径为键、以 SHA-256 小写十六进制摘要为值的对象。可绑定全部或部分来源。工作进程排队后会对输入的私有副本再次核验，防止编辑错版本。需要保留动作总时长时还可在 `motion_compose` 指定 `expectedFrames`，融合后帧数不符则停止。

新任务的 `done` 状态带有 `rlink`。其中 `sources` 列出来源，`sourceHashes` 记录实际输入摘要，`artifacts` 与 `files` 一一对应。每项含类型、角色、路径、大小和内容摘要。重查时若输出被替换或缺失，接口返回 `motion.artifact_changed`。请另存修改后的版本。生成的多份候选通过 `candidate` 区分，自动审片只对应第 1 份。优先编辑 `motion.clip`，同时查看 `fidelity`。含估算轨迹的版本会标注 `contains_estimated_pose`，跨骨架重定向会标注 `retargeted`，外部或未知来源为 `untracked`。审片代理不能作为手指保真依据。

拼接任务的 `timeline.ranges` 给出源区间和 30 fps 输出区间，帧号从零开始且右端不含。重叠区同时保留两个来源。`seams` 的 `peakPair` 为重叠内根位移最大的一对相邻帧。`contactPairs` 统计至少一个脚部通道连续接触的相邻帧对数，`maxContactStepMetres` 仅在这些通道上测量水平位移，证据为空时取 null。接触标签依赖速度，不能据此判定没有滑脚。`checks` 将滑脚保留为待核查，生成 UE 包也不会自动宣称在目标项目中完成验收。

每个新作业在进入 `done` 前把结果和清单的校验值写入独立的 `delivery.json`。移动或备份时请保留完整的作业目录。校验值能发现意外修改。拥有该目录写权限的人也可以改写校验值，因此它不提供身份认证，不能替代对导入脚本的信任检查。

### 基础调用

先调用 `kimodo_info` 获取工作目录、可用模型、历史任务和输入文件。外部素材放入该目录的 inbox，MCP 参数只接受依据此目录的相对路径，使用正斜杠。每次操作写入独立的 jobs/<id>。不接受任意命令、工作区外路径或指定覆盖输出。要配合工作台的文件工具，可把 studio 选为工作区。

| 工具 | 用法 |
|---|---|
| motion_compose | 拼接或导出全骨骼动作。传 clips 数组，使用 kimodo_status 等待任务完成。 |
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
