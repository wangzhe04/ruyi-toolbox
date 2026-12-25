# Ruyi HyperLink 2.0 与 v1 协议

**中文** · [English](10-ruyi-hyperlink_EN.md)

Ruyi HyperLink 在一个项目内跟踪任务、素材来源和选择历史。2.0 沿用 `ruyi.hyperlink.v1` 回执、`rlink` 字段、[组件登记 schema 1](00-component-registry.md) 和 15 点 `ruyi.motion.v1`。可连接 Motion Engine 1.2 或 2.0、ASR shim 与工作台视频取帧。按工具声明和实际回执启用新增功能，旧任务缺少的质量和预览证据保留为未知。

## 从候选到工程

1. 先查 `kimodo_info` 和 `tools/list`。生成时可选 `reviewCandidate` 和 `quality.mode=per_candidate`。接收数、总样本数、轮数、时间预算和部分完成的语义见引擎随附的 MOTION_2.md。`state=partial` 允许逐一查看通过的主件，仍需明确选择。自动审片失败可单独补审。
2. 在工作台用 `hyperlink` 的 `library` 和 `compare` 选择候选。评分、预览和质量报告按源路径及 SHA-256 关联。独立的 `kimodo_status` 加 `scope=masters` 只检查主件，原交付记录不被改写。单独验证失败时不得继续复用同一主件。`motion_analyze` 完成后还要检查 `analysis.status`，任务完成允许同时报告质量失败或证据不足。
3. 局部修改可选身体部位和强度。`rebuild` 给出直接受影响的可执行建议，`hyperlink_select` 携带 `planFrom` 保存多层计划。任何受影响的输入都能阻止复用。旧分支和先前计划的现成结果先按作业 ID 复核。执行、重试、选择和写入工程各自遵循已有权限。
4. 导出剪辑清单只含指纹、相对素材标识、时间关系和锚点，不含媒体本身。先复制有权使用的素材并在新项目登记，再预检、解决候选歧义、显式保存。清单不授予编辑器权限，也不能覆盖已有工程。
5. 工程授权与回读（见引擎随附的 EDITORS.md）区分导出文件、原生资产重载和 Godot 角色播放。遇到创建后中断，先检查原任务与工程状态。只有归属可证且授权仍有效时才仅验证已有资产。

## 接入方式

下表是工作台内置支持的几种。你自己的 MCP 组件从工作台 3.1 起写一份声明就能参加，规则见工作台仓库的[《把你的组件接进 HyperLink》](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)。

| 组件 | 协商 | 兼容路径 |
|---|---|---|
| Motion Engine | `kimodo_info.rlink` 声明能力，提交参数以实际 `tools/list` 为准。MCP 2025-06-18 和 2025-11-25 额外给 `structuredContent` | 四种已支持的 MCP 版本均保留 JSON 文本和原来的八个工具。1.1.0 可按 ID 等待与查询，旧产物标为未核验 |
| ASR shim | 工作台向已启用并正在运行、回环地址与端口匹配的 `toolbox-asr-shim` 发出 `X-Ruyi-HyperLink: 1`，使用已有转写接口 | 没有请求头时保持既有响应。旧服务的返回文本可继续使用，没有依据时不生成时间戳。流式麦克风不变 |
| motion-reference | 原生 `motion_build` 返回值上附加四个产物摘要 | 不改 worker 的请求或文件。代理保留 15 点精度标记 |
| 本地视频 | 显式请求 `file_read` 的 `as=image, videoMode=frames` | 原有整段输入、概览、时间窗和字幕路径不变 |

[成功交付的生产端 JSON Schema](ruyi-hyperlink-v1.schema.json)用于检查返回值中 `rlink` 的基本结构。它不适用于能力描述、进行中的作业、旧协议补充信息或工作台投影。未知可选字段可忽略。未知主版本、缺少必要字段、摘要变化或时序矛盾时禁止声称验证通过。JSON Schema 不能代替工作台的授权检查和引擎对真实文件的核验。

## 对话示例

> 用 Kimodo 生成两个两秒的行走候选。保留完整动作，先比较，再将两个候选拼接成 108 帧。看一下接缝和 UE 导出情况。将选中的动作保存为 walk 轨道的第一版。

1. 运行 `kimodo_info` 确认模型已在本机，提交 `kimodo_generate`，设置 `samples=2`。如意自动等待。查看 `state`，若仍在运行，可用 `kimodo_status` 和原 ID 继续。`rlinkWait` 只在如意的桥接工具参数中使用，直接调用 MCP 时请省略。
2. 从结果或 `hyperlink` 的 `inspect` 记录中取 `type=motion.clip` 且 `role=master` 的两个引用。引用形如 `rlink:<32位run>:<从零开始的序号>`。下例是原生 `hyperlink` 的动作规划参数，引用需替换为实际返回值。

```json
{
  "action": "compose",
  "clips": [
    {"ref": "rlink:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:2", "startFrame": 0, "endFrame": 60},
    {"ref": "rlink:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:6", "startFrame": 0, "endFrame": 60, "blendFrames": 12}
  ],
  "expectedFrames": 108,
  "unreal": true,
  "stabilizeFeet": true
}
```

3. 规划器仅返回可检查的 `motion_compose` 参数，包括 `expectedSources` 与 `expectedFrames`。执行仍经原 MCP 权限入口。已知来自估算姿态的输入无法用于这个高精度规划器。普通 MCP 仍支持代理输入，并保留其精度来源。`untracked` 表示缺少历史来源，不能据此推断原始采集精度。
4. `hyperlink` 的 `observe` 返回指定接缝的数值证据与局部取帧参数。只对版本、时间轴和帧率均对应的预览片执行该计划。`review.mp4` 是低精度参考片，不能证明最终手指旋转或 UE 资产质量。`compare` 可比较两个同类任务的记录。
5. 读取 `hyperlink` 的 `selected` 后，向 `hyperlink_select` 传入 `track`、`expectedRevision`、`run`、`digest` 及候选 `ref`。新轨道预期版本为 0。存在多个主文件时必须指明候选。版本冲突时保留两个结果，重新读取选择后再决定。选择只更改项目记录，不改写原件，也不运行导入脚本。

## 一次执行与版本语义

- 工作台的 `run`、引擎 `id`、素材 `ref`、内容 `sha256` 和轨道 `revision` 分别代表处理记录、实际作业、文件引用、字节指纹和用户的选择历史。引用不是访问凭证。接收者每次都要核对组件、工作区和权限。
- 支持幂等提交的动作工具可传 32 个小写十六进制字符的 `idempotencyKey`。工作台在缺省时为每次独立提交生成新键。按 UTF-8 计算 `SHA256("ruyi.hyperlink.v1/motion/" + key)` 前 32 个小写十六进制字符即作业 ID。重复相同的键、操作、参数及来源摘要会返回原作业，参数冲突会被拒绝。丢失响应时先查原 ID。旧服务如果没有返回 ID，只能标为未知，不能保证安全重试。
- 任务的 `running`、`cancelling` 不代表交付。`failed` 和 `cancelled` 应停止后续发布。`unknown` 或 `invalid` 需要复核。取消是协作式的。中止等待不代表引擎已经取消。重新打开工作台后，先 `hyperlink list`，再查询记录中绑定的 `jobId`。本版不对进程中断的扩散推理做断点续算。
- 文件保留在引擎自己的 studio 中。工作台记录不包含模型权重、音视频原件或转写正文。动作提交可指定 `expectedSources` 对象，将相对路径映射到文件 SHA-256。排队后会对实际工作副本再次检查。交付清单和文件在重新查询时复核。校验用于识别内容变化，无法认证可任意修改本机文件的写入者。
- 骨架坐标、长度单位、旋转表示、骨架名、候选序号和精度应随主文件携带。接缝和源区间统一从 0 开始，右端不含。拼接后的成片固定 30 fps。`timeline.ranges` 保留重叠区两条来源。`maxRootStepMetres`、`contactCorrectionMetres` 和接触期位移是不同指标。没有经过目标网格回读，UE 状态只能是交付了导入包。

## 音视频和离线要求

- ASR 来源哈希对应原音频字节，转写哈希对应返回文本的 UTF-8 字节。`[startMs,endMs)` 对应解码窗口，`[startByte,endByte)` 对应 UTF-8 字节区间。工作台复核边界与覆盖，完整 PCM WAV 可独立核对时长。其他编码时长由组件提供。窗口不能当作逐字对齐。`hyperlink observe` 可以按毫秒筛选窗口，使用前仍需与正文摘要核对。
- 精确取帧示例为 `{"path":"motions/review.mp4","as":"image","videoMode":"frames","firstFrame":48,"endFrame":60,"overviewCount":4}`。窗口和概览合计上限为 24 帧，受保护内容最多 4 帧。去重后可能少于请求数。解码器按帧索引和实际显示时间返回 `frameIndices` 与 `timestampUs`，拒绝无效或不完整的范围。单独窗口终点至多 12000，加全片概览时源片至多 6000 帧。这里返回的是静帧，没有音轨，也无法证明远端模型实际看完所有画面。
- 保持已有的 AMD 联网准备、NVIDIA 离线自检流程。HyperLink 不下载模型，不要求远程注册中心。工作台对话模型另配。若要求严格断网，需要使用本地对话模型并保持目标环境离线。组件本地计算不等于选择云模型时工具结果不会外发。
- 设置环境变量 `RUYI_HYPERLINK=0` 后重新启动工作台，可关闭增强任务管理及本地 ASR 协商。精确取帧作为显式文件检查能力保留。工作数据加密开启时禁用明文记录持久化及查询，现有历史不会自动迁移。隐私模式遵循工作台已有媒体限制。

## 验证入口

- Motion Engine 独立维护，说明随安装包提供。ASR 见 [asr-shim](../asr-shim/README.md)。授权权重和本地录音不进入仓库。
- 工作台的实现在 [ruyi-workbench-oss](https://github.com/wangzhe04/ruyi-workbench-oss)。在该仓库用 `node dev-harness/ruyi-hyperlink.e2e.js` 运行隔离测试，也可追加真实登记目录及生成任务 ID 进行本机复核。
- [ASR 自检脚本](../asr-shim/scripts/verify-hyperlink.cjs)支持新旧本地服务。提供可信源码路径、已有虚拟环境和模型目录、合成语音样本即可。

## 正式版 1.0 的能力扩展

旧客户端可继续使用原有八个动作工具和文本返回。工作台使用可选字段，新的编辑器接入提供额外的两个工具。读取 `kimodo_info.rlink` 和实际工具清单后按能力调用。GPU 的调度和释放策略见 [本地计算资源](11-ruyi-compute.md)。

### 依赖图和项目时间轴

1. 用 `file_read` 加 `hyperlinkAsset:true` 在当前项目登记音频、视频、动画或 SRT/VTT 字幕，获取带 SHA-256 的本地引用。此调用只返回摘要和字幕时间，不将原文件提交给模型。用 `audio_transcribe` 获取解码时间与字节映射。
2. 将已有的 `run`、`digest`、`ref`、`expectedRevision` 和可选 `layers` 一起交给 `hyperlink_select`。一次原子选择会保存一份可回查的时间轴快照。必须包含主选素材。每个媒体层有来源 `ref`、项目起点 `atMs`、可选来源裁剪范围 `[inMs,outMs)` 和轨道标识 `lane`。无法测量时长时必须提供 `outMs`。标记用简单的 `event` 标识和 `atMs`。可通过 `dependsOn` 指向本快照中前面的媒体层索引，表示编辑依赖。
3. `hyperlink` 的 `timeline` 操作按轨道选择、修订号和毫秒窗口返回重叠的字幕、转写、视频、动作、过渡和事件。ASR 的字节范围始终是整个解码窗口（超过 128 段的录音，是相邻的几个窗口）。视频层可得到面向重点区间的 `file_read` 参数，需另外提供经核实的对应文件路径。时间轴最多 48 层、24 小时。每层一次查询返回前 32 个相交的字幕或 ASR 窗口，超出时标记 partial，缩小时间窗口可继续查询。
4. `graph` 根据 `run` 或 `ref` 查询上下游。使用 `impact` 可检查将受影响的下游，带帧区间时识别未触及的裁剪版本。按 `offset` 每次最多返回 80 项。input 表示产物路径和摘要匹配，matching_content 表示字节一致，editorial 表示当前修订中声明的编辑依赖，selected 和 placed 表示轨道使用关系。旧修订仍可从原时间轴查询。仅凭摘要相同无法证明是同一文件。图只反映当前项目内可见、已经登记的记录，离线编辑后应先重新登记或检查上游的 `kimodo_status`。

### 自动质量检查、局部重生成和增量执行

对 `kimodo_generate` 可传以下质量要求。示例数值只是用户可选的制作约束，不能作为所有动作的统一合格线。

```json
{"quality":{"attempts":3,"maxRootStepMetres":0.18,"peakRotationDegrees":90,"maxContactStepMetres":0.05}}
```

一次调用中加载一次模型，检查每个样本的最大单帧根位移、局部旋转角度及接触预测期间的脚部水平位移。只有明确设置的阈值才参与判断。缺少要求的接触证据也会失败。失败时递增随机种子，最多生成四轮。全部失败时任务状态为 failed，保留各轮指标，不会发布失败候选。用户没有设置 quality 时保持单轮。过渡质量和语义仍需另行审看。

- `hyperlink` 的 `patch` 为原始主文件、英文提示及 `[startFrame,endFrame)` 产生 `kimodo_generate` 参数。默认最多两轮、峰值旋转上限 120°。工作台的一次局部提案支持 4–300 帧。短于一秒时，模型生成一秒上下文，取中间片段并偏移约束。使用原骨架对应的模型，锁定源摘要并在边缘融合。新文件发布前逐通道比对窗口外的 NPZ 数据，原件不变。
- `rebuild` 输入原始 `ref` 和新的 `replacement`。有生产端局部替换证据时，裁剪区间未重叠的任务可以复用。对受影响的直接拼接任务，工作台生成锁定输入及相同设置的幂等调用。仍需经过 MCP 工具授权执行，然后对下一层重复此操作。拼接时完整重建该成片的派生通道。编辑器、缺参数的旧记录及其他操作会提示另行复核，不会静默写工程。
- 引擎随附的 EDITORS.md 包含本地工程授权、版本读取与原生导入回读。导出包不代表导入成功。只有 `motion_editor_import` 的回读记录能将本次交付标记为 editor_asset_reloaded。
