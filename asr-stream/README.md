# 实时语音识别（asr-stream，sherpa-onnx）

**中文** · [English](README_EN.md)

它让如意工作台的麦克风**边说边出字**。识别在你自己的电脑上做，不用显卡。

## 能做什么

装好以后如意会自动发现并接入它。输入框的麦克风原来是说完一句、停一下才出字，现在说的同时字就在出。

- 例如：点麦克风，说「今天下午三点开会，请帮我记一下」，看着字跟着出来。
- 中文、英文都能认（缺省模型）。
- 热词（希望它优先认对的词）可以自己配。如意会把「语音词库」里你自己的词带给它。
- 用下面的命令安装时，缺省还会带一个整句识别模型：每句话说完以后再认一遍，悄悄改掉错字。
- 附件里的长录音会在安静的地方切开，一段段识别再接起来。要带时间的全文或字幕，用[长录音转写](../audio-notes/README.md)。

改错这一步叫第二遍。除了整句识别模型，也可以由[本地语音识别](../asr-shim/README.md)、你在如意里配的云端语音识别，或如意里的「大模型改字」来做。这几个组件互不依赖。只装本组件也能用，只是错字没人改。

## 做不到什么

- 边说边出的第一遍字**没有标点，英文全是大写**。专业词容易听错，例如「pull request」。这些要靠第二遍改。
- 嘈杂环境、方言、数字和日期，明显不如[本地语音识别](../asr-shim/README.md)。
- 附件只认 wav 声音文件。mp3、webm 请交给本地语音识别或云端识别。
- 带数字、符号或生僻字的热词可能认不了，会被跳过，其余照常生效。

## 需要什么

- 一台 Windows 电脑。只用处理器，不用显卡。
- 内存：约 0.3 GB；装了整句识别模型的约 0.6 GB。它启动后一直占着这些内存。
- 磁盘空间：运行环境约 97 MB；实时识别模型用到的文件约 200 MB（缺省下载的压缩包约 500 MB）；整句识别模型约 230 MB。用办法二从 GitHub 下载时，压缩包里用不到的文件也会留在 `models` 里，占用会更大；想少占地方，用带 `-Source hf` 的命令。

## 安装

安装时需要联网下载。下面两种办法选一种。

### 办法一：用组件管理器（不用输入命令）

按[组件管理器的说明](../manager/README.md)打开它，选「安装或更新」，装好以后重新打开如意。

### 办法二：用命令

下载到电脑上的 ruyi-toolbox 文件夹里有一个 `asr-stream` 文件夹。打开它，在空白处点右键，选「在终端中打开」（Windows 10 是按住 Shift 点右键，选「在此处打开 PowerShell 窗口」）。出现的窗口叫终端（输入命令的地方）。下面每一步都是把命令复制进去，按回车，等它做完。

如果终端是用别的方式打开的，先输入下面这行进入文件夹，`<ruyi-toolbox>` 换成 ruyi-toolbox 文件夹的位置，引号留着：

```powershell
cd "<ruyi-toolbox>\asr-stream"
```

**第 1 步：装好小工具 uv。** uv 是帮忙准备运行环境的小工具（[官方网站](https://docs.astral.sh/uv/)）。电脑上已经有的话跳过。没有的话运行下面这行，做完后关掉终端，重新打开一个。

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**第 2 步：准备运行环境。** 这一步装好识别用的软件，很快。顺利的话会看到「装好了。」。这时还没下载模型，看到「装完了，但自检有问题（多半是还没下模型，见上面几行）。」也可以继续做下一步。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

**第 3 步：下载模型并向如意登记。** 登记就是写一个小文件，让如意知道有这个组件。顺利的话最后会看到「好了。如意下次启动就会自动发现并拉起它，输入框的麦克风会变成边说边出字。」。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1
```

模型缺省从 GitHub（国外的代码网站）下载。在大陆下载很慢的话，按 Ctrl+C 停下，改用下面这行，从 HuggingFace 镜像（模型网站的国内可用副本）下载：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1 -Source hf
```

不想要整句识别模型，在命令末尾加 `-NoOffline`。

**第 4 步：重新打开如意。** 打开设置，在「模型与服务」里点「语音识别」，「实时识别（边说边出字）」会自动选中它。

## 你的录音和文字去了哪里

- 声音只放在内存里，在这台电脑上识别。
- 服务只接受本机的连接（地址 `127.0.0.1`）。
- 认出来的文字交给如意。日志（程序的运行记录）不记文字。
- 第二遍如果选云端语音识别，那一步就不是在这台电脑上做的。
- 安装时要联网下载软件和模型。

## 出了问题怎么办

用组件管理器装的，打开组件管理器：选 2 体检，它会说缺什么；选 1 再装一次可以补齐。

下面的命令只适用于用命令装的（办法二），在 `asr-stream` 文件夹里打开终端后运行。

| 你看到什么 | 怎么办 |
| --- | --- |
| 安装时提示没找到 uv | 做上面第 1 步，重新打开终端 |
| 模型下载很慢或下不动 | 用带 `-Source hf` 的命令再运行一次 |
| 字没有标点、英文全是大写、专业词听错 | 第一遍就是这样，靠第二遍改。也可以把常用的词加进如意的「语音词库」 |
| 中文热词有效，英文热词没有效果 | 可能是模型文件夹里缺一个叫 `bpe.vocab` 的文件。再运行一次 `download-model.ps1` 会补上 |
| 提示整句识别模型没下全或下载失败 | 再运行一次带 `-Source hf` 的下载命令 |
| mp3 或 webm 附件识别不了 | 本组件只认 wav。交给本地语音识别或云端识别 |

## 停用与卸载

- **停用**：在如意的设置页里停用。
- **用组件管理器装的**：打开组件管理器，选 4 卸载，里面也有「只停用」。
- **用命令装的，撤销登记**：在终端里运行 `.venv\Scripts\python.exe -m ruyi_asr_stream unregister`。
- **用命令装的，彻底卸载**：做完上一条，再删掉 `asr-stream` 文件夹里的 `.venv` 和 `models` 两个文件夹。

本组件不写注册表（Windows 保存设置的地方），不设开机自启。

---

## 给开发者

本组件把 sherpa-onnx 的**流式** Zipformer 包成一个只在本机监听的小 HTTP 服务。它管第一遍（立刻出字）。第二遍（句尾静默改错）由本组件的 SenseVoice、[`asr-shim`](../asr-shim/)（Qwen3-ASR）或任何在如意里配的云端语音识别负责，两个组件并存、互不依赖。venv、模型都在本目录内，不进 git。

### 运行方式与热词

- 只绑 `127.0.0.1`；音频只在内存里；日志不记文本。
- **CPU 推理、不用显卡、不用 torch**；模型启动即加载、常驻：约 0.3 GB 内存，装了整句识别模型的约 0.6 GB。
- 附件里的长录音会在 10 到 25 秒之间最安静的地方切开，一段段识别再接起来。要带时间的全文或字幕，用 [`audio-notes`](../audio-notes/)。
- 中英双语（缺省模型）；热词可配。如意会把「语音词库」里你自己的词在开会话时作为热词带过来。
  英文热词要按模型的 BPE 切：模型目录里得有 `bpe.vocab`（GitHub 包自带；HF 镜像装的重跑一次 `download-model.ps1` 会补），
  组件自己探测切词口径（`cjkchar+bpe`）并把英文转成模型词表的大写，缺了 `bpe.vocab` 只是英文热词不生效、中文照常。
  模型编不出来的热词（带数字、符号或生僻字的）会跳过，其余照常生效，日志只记跳过了几条。

### 接口（「有会话的 HTTP」，不是 WebSocket）

| 路由 | 说明 |
| --- | --- |
| `GET /health` | `{ok, component:"ruyi-asr-stream", version, loaded, sessions, model}` |
| `POST /v1/stream/sessions` | 开会话，返回 `{id, sampleRate:16000}`；体可带 `{"hotwords":["…"]}`（≤ 200 条 × 40 字）；超 4 个活会话时返回 429 |
| `POST /v1/stream/sessions/{id}/audio` | `Content-Type: audio/L16; rate=16000`，体 = 16 kHz 单声道 PCM16LE，单块 ≤ 1 MB；返回 `{partial, finals:[{text,startMs,endMs}]}` |
| `POST /v1/stream/sessions/{id}/finish` | 冲尾巴、关会话，返回 `{finals}` |
| `DELETE /v1/stream/sessions/{id}` | 关会话，返回 204 |
| `GET /v1/models` | 本进程提供的模型：流式那个（`capabilities:["asr-stream"]`）＋ 配了离线整句识别时再加一个（`["asr"]`） |
| `POST /v1/audio/transcriptions` | **131c**：离线整句识别（SenseVoice，CPU），OpenAI 形 multipart（`file` 必填，只认 **WAV**），返回 `{text, language}`；没配时返回 409 `offline_not_configured` |

如果 PCM WAV 的采样数少于文件头声明的数量，服务会返回 HTTP 400 和 `incomplete_audio`。请重新提交完整文件。

会话 30 s 没音频自动关闭。`Host` 头不对、带 `Origin` 头一律 403（与 asr-shim 同一套闸）。

#### 不要显卡的第二遍：SenseVoice（131c）

`download-model.ps1` 缺省会一并下载 SenseVoice-small int8（约 230 MB），登记时同时 `provides` `asr`——如意的「整段识别」候选里就多一个
本地、CPU、不装 torch 的选项，句尾自动改错不再非得有显卡。评测（52 号文 §4）：一句 4.5 s 音频 0.25 s，错字率比第一遍好 3–4 倍、
接近 Qwen3-ASR-0.6B。不想要：`-NoOffline`。它只认 WAV：附件里的 mp3／webm 请交给 asr-shim 或云端识别。

### 配置（全部走环境变量或命令行）

| 环境变量 | 缺省 | 说明 |
| --- | --- | --- |
| `RUYI_ASR_STREAM_PORT` | `8791` | 监听端口；如意可能另挑一个经它告诉本服务 |
| `RUYI_ASR_STREAM_MODEL_DIR` | 空（必填） | sherpa-onnx 流式 transducer 模型目录（含 `tokens.txt` 与 encoder/decoder/joiner onnx；encoder、joiner 优先用 int8 版） |
| `RUYI_ASR_STREAM_MODEL` | `zipformer-bilingual-zh-en` | 如意里显示的模型名 |
| `RUYI_ASR_STREAM_THREADS` | `2` | onnxruntime 线程数 |
| `RUYI_ASR_STREAM_RULE1_SEC` / `RULE2_SEC` / `RULE3_SEC` | `2.0` / `0.8` / `20` | 端点规则：一直没说话的静音／说过话之后的静音／单句最长 |
| `RUYI_ASR_STREAM_HOTWORDS_FILE` | 空 | 热词文件（一行一个；sherpa 原样读，英文请写大写） |
| `RUYI_ASR_STREAM_DECODING` | `modified_beam_search` | **131a**：缺省 beam search（4 条路径）。评测里比 greedy 在嘈杂条件下少 13% 错字、每块耗时不变；想回 `greedy_search` 就设它 |
| `RUYI_ASR_STREAM_OFFLINE_MODEL_DIR` | 空 | **131c**：SenseVoice 目录（`tokens.txt` + `model(.int8).onnx`）。给了就开 `/v1/audio/transcriptions`，登记时同时提供 `asr` |
| `RUYI_ASR_STREAM_OFFLINE_MODEL` / `OFFLINE_THREADS` | `sensevoice-small` / `2` | 如意里显示的离线模型名／它的线程数 |
| `RUYI_ASR_STREAM_MAX_SESSIONS` / `IDLE_SEC` | `4` / `30` | 并发会话上限／空闲回收 |
| `RUYI_TOOLBOX_PARENT_PID` | 空 | 如意拉起时会给：父进程没了就自己退出 |

子命令：`register` / `unregister` / `doctor`。排障：`scripts\start.ps1` 前台起、`scripts\smoke.py <wav>` 按块送一段音频看 partial／final 与耗时。

### 实测（2026-09-21，本机 CPU：AMD Ryzen 笔记本，2 线程）

模型 `sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20`（int8 编码器 182 MB）。样例是 Windows 语音合成造的 16 kHz 单声道 WAV。

| 量的是什么 | 实测 |
| --- | --- |
| 启动到 `/health` 就绪（含加载模型） | **2.1 s** |
| 每块 250 ms 音频的解码耗时 | **16–39 ms** |
| 5.43 s 中文，尽快送 | 端到端 0.56 s（＝ 22 块 × 解码）；逐字正确 |
| 18.9 s 中／英／中三句（各隔 1 s 静音），按真实时间送 | 三句各自在**句尾后约 1 s** 收口（端点规则 rule2 = 0.8 s + 一块粒度） |
| 英文那句 | `PLEASE REMIND ME TO REVIEW THE POOR REQUEST …`（全大写、无标点，「pull」听成「poor」—— 这就是第二遍要改的） |

#### 换到 sherpa-onnx 2.0.4 前后对比（2026-12-23）

0.2.0 起要求 sherpa-onnx 2.0.4 以上。旧的 1.x 轮子编进了 GPL-3.0 许可的 espeak-ng，上游从 2.0.0 起移除。
实际核对过两版的 Windows 文件：1.13.8 里有 50 个 `espeak_` 函数，2.0.4 里一个也没有。

同一台电脑（Ryzen 5 5500）、同一批 14 段录音（共 103 秒，11 段来自模型自带的样例，3 段是 Windows 合成语音），每版各跑两遍：

| 量的是什么 | 1.13.8 | 2.0.4 |
| --- | --- | --- |
| 边说边出的字、分句位置、带热词的结果、整句识别 | — | 与旧版**逐字相同**（14 段全部） |
| 流式解码耗时 ÷ 音频时长 | 0.092 / 0.101 | 0.090 / 0.099 |
| 整句识别耗时 ÷ 音频时长 | 0.057 / 0.061 | 0.058 / 0.062 |
| 虚拟环境大小 | 93 MB | 97 MB |

已经装过旧版的，重跑一次 `scripts\install.ps1` 就会换掉。旧版能继续用，但不要把它打包给别人；打包工具会自动跳过旧轮子、改带新的。

### 已知限制（技术细节）

1. 第一遍**没有标点、英文全大写**，专业词（如 pull request）容易听错 —— 都靠第二遍改。第二遍可以是本组件自带的 SenseVoice（131c）、asr-shim、云端识别，或如意里的「大模型改字」。
2. 嘈杂环境、方言、数字日期明显不如 Qwen3-ASR。换模型不解决（52 号文 §2：纯中文模型在夹英文术语的话上反而差，Paraformer 丢尾字）。
3. 只支持 sherpa-onnx 的流式 transducer 模型；Paraformer 流式版要改一行构造，先没做。
4. 离线整句识别只认 WAV（零第三方依赖）。

### 许可

本组件是 Apache-2.0。运行库：sherpa-onnx 2.x 为 Apache-2.0，其中的 ONNX Runtime 为 MIT，numpy 为 BSD-3-Clause。
模型由 `download-model.ps1` 从原站下载，不随本仓库分发，各自遵循原作者的许可；SenseVoice 使用 FunASR 模型许可 1.1，不是标准开源许可，使用和转发时要署名并保留模型名。
核对过哈希的精确版本见 [`requirements-win.txt`](requirements-win.txt)。

### 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

不载真模型、不联网（后端可注入，测试用假的）。
