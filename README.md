# ruyi-toolbox

**中文** · [English](README_EN.md)

[如意工作台](https://github.com/wangzhe04/ruyi-workbench-oss)的可选组件，以及让组件接入工作台的 **HyperLink** 约定。

工作台本身不带模型和大型依赖。语音识别、动作生成这类需要额外安装的能力做成独立组件，装好后由工作台自动发现，不用时可以停用或删除。工作台不依赖本仓库。

- 想使用组件：看[现有组件](#现有组件)。
- 想把自己的程序接进来：看[接入一个新组件](#接入一个新组件)，完整步骤在[组件接入指南](docs/12-hyperlink-component-guide.md)。

## HyperLink 是什么

HyperLink 是组件与工作台之间的三份约定，全部在本机运行，可以只用其中一份。

**HyperLink 2.0** 是产品版本，协议没有变：登记仍是 schema 1，回执仍是 `ruyi.hyperlink.v1`。为 1.0 写的组件不用修改。2.0 新增的是工作台里的用法，例如生成前检查动作计划、连续多段动作、对白和音乐卡点、导入 Unreal 和 Godot 后核对，以及多个对话排队使用同一个引擎。

| 约定 | 解决什么问题 | 文档 |
|---|---|---|
| **登记** | 工作台怎样发现、启动和停用组件 | [组件登记](docs/00-component-registry.md) |
| **回执** `ruyi.hyperlink.v1` | 一个结果由什么素材做出来，做过哪些检查，能否进入项目历史 | [HyperLink 协议](docs/10-ruyi-hyperlink.md)、[JSON Schema](docs/ruyi-hyperlink-v1.schema.json) |
| **GPU 排队** `ruyi.compute.v1` | 多个本地模型轮流使用同一块显卡 | [GPU 排队](docs/11-ruyi-compute.md) |

```text
你的组件 ── 登记文件 ──────────────▶ 工作台发现并启动
        ◀─ 调用工具（MCP 或 HTTP）── 模型或用户发起
        ── 结果 + rlink 回执 ──────▶ 核对后进入项目历史
        ◀─ 轮流使用显卡 ───────────▶ 其他组件
```

## 接入一个新组件

最常见的做法是写一个标准的 stdio MCP 服务，再放一份登记文件。组件不需要引用工作台的代码，也不限定语言。

1. 让你的 MCP 服务能用一条命令启动。
2. 把下面的内容存为 `%USERPROFILE%\.ruyi-toolbox\components\my-tool.json`，路径换成你自己的绝对路径：

   ```json
   {
     "schema": 1,
     "id": "my-tool",
     "kind": "mcp",
     "name": "我的工具",
     "version": "0.1.0",
     "run": {
       "command": "D:\\my-tool\\.venv\\Scripts\\python.exe",
       "args": ["-m", "my_tool"],
       "cwd": "D:\\my-tool"
     },
     "mcp": { "transport": "stdio" },
     "storesText": true,
     "sendsOut": false,
     "needs": { "workbench": "3.1.0", "contract": [1, 1] },
     "licences": [{ "part": "code", "name": "my-tool", "licence": "Apache-2.0" }]
   }
   ```

   后四项说明它会不会存你的话、内容会不会离开这台电脑、需要哪个版本的如意、用了哪些许可，含义见[登记约定 §2.5](docs/00-component-registry.md)。

3. 重启工作台。首次接入会有提示，之后可在设置里单独停用。删除这份文件就是卸载登记。

### 今天能接到哪一步

| 你的组件 | 登记 | GPU 排队 | 回执进入项目历史 |
|---|---|---|---|
| 给模型用的工具（MCP） | 直接可用 | 声明里写 `gpu` 即可 | 声明里写 `studio` 和 `files` 即可，类型自己定 |
| 语音识别服务（`asr`、`asr-stream`） | 直接可用 | 使用 `asr` 角色 | `asr-shim` 已支持 |
| 其他类型的服务，例如朗读 | 工作台还不认识，请做成 MCP | 同第一行 | 同第一行 |

工作台 3.1 起，增加新类型的组件**不用改工作台**。声明怎么写、做完要交回什么，以工作台仓库的[《把你的组件接进 HyperLink》](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)为唯一依据。
只有两种情况需要先提交 issue：需要新的**服务**类型，或者想以新角色直接参加 `ruyi.compute.v1` 排队。

### 参考实现

| 想学什么 | 看哪里 |
|---|---|
| 登记和取消登记 | [asr-shim/ruyi_asr_shim/registry.py](asr-shim/ruyi_asr_shim/registry.py) |
| 生成回执 | [asr-shim/ruyi_asr_shim/hyperlink.py](asr-shim/ruyi_asr_shim/hyperlink.py) |
| GPU 排队 | [asr-shim/ruyi_asr_shim/ruyi_compute.py](asr-shim/ruyi_asr_shim/ruyi_compute.py) |

## 现有组件

| 组件 | 用途 | 接入情况 |
|---|---|---|
| [asr-shim](asr-shim/) | 本地语音识别，提供 OpenAI 兼容的转写接口，音频不离开本机 | 登记、回执、GPU 排队 |
| [asr-stream](asr-stream/) | 实时语音识别，边说边出字，使用 CPU。可与 asr-shim 配合，句尾自动更正 | 登记 |
| [audio-notes](audio-notes/) | 把最长两小时的录音转成带时间的文字和字幕，使用 CPU，不联网。中断后接着做 | 登记、回执 |
| [scan-text](scan-text/) | 读出扫描件、照片和 PDF 里的印刷文字，带页码和位置，使用 CPU，不联网。画着线的表格可以做成 Excel 草稿，由你对照原图核对。不读手写 | 登记、回执 |
| [mcp](mcp/) | 预留给补充的 MCP 服务 | 暂无代码 |

**怎样安装**：用[组件管理器](manager/README.md)，双击就能装、更新、回退和卸载，电脑上不需要有 Python。显卡版 `asr-shim` 目前要先按它自己的说明装一次，再由管理器接管。

每个组件单独安装，步骤见各自的 README。要搬到另一台电脑，用 [tools](tools/README.md) 里的脚本把组件打成一个压缩包，在新电脑上双击安装即可。

**如意动作引擎**从 2.0 起独立维护，采用单独的许可，不在本仓库。1.x 的源码保留在 `kimodo-v*` 和 `motion-engine-v*` 标签中，仍为 Apache-2.0。它遵守同一套 HyperLink 约定。

## 文档

| 文档 | 内容 |
|---|---|
| [组件接入指南](docs/12-hyperlink-component-guide.md) | 登记、服务要守的规则、共用显卡、提交前检查 |
| [把你的组件接进 HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)（工作台仓库） | 声明、作业状态和交付单的唯一依据 |
| [组件登记](docs/00-component-registry.md) | 登记文件的全部字段和启动规则 |
| [HyperLink 协议](docs/10-ruyi-hyperlink.md) | 回执、项目历史、时间轴和安全边界 |
| [GPU 排队](docs/11-ruyi-compute.md) | 锁、让位规则和显存估算 |
| [组件包与组件管理器](docs/14-component-packages.md) | 包的格式、许可核对、安装和卸载的每一步 |
| [把已装的组件搬出开发目录](docs/13-move-installed-components.md) | 为什么要搬、怎样搬、怎样回退。只有在开发仓库里直接安装过的人需要看 |
| [能力状态表](docs/03-expansion-roadmap.md) | 每项能力是规划、评测过还是已建，在 Slim 包和 Full 包里各是什么情况 |
| [asr-shim 方案](docs/01-asr-shim-plan.md)、[asr-stream 方案](docs/02-asr-stream-plan.md) | 两个语音组件的设计 |
| [文档解析评测](evaluation/document-parser/README.md) | 选型用的开发工具，不是可用组件 |

## 参与开发

- 一个组件一个顶层目录，独立安装，自带 README、测试和许可证说明。
- 虚拟环境、模型权重和录音不进入仓库。
- `.ps1` 使用 UTF-8 with BOM 和 CRLF，否则 Windows PowerShell 5.1 会读错中文。
- 修改登记或协议时，在工作台仓库同步实现和测试。旧组件必须继续可用。

## 许可

[Apache-2.0](LICENSE)。模型和第三方库遵循各自的许可。
