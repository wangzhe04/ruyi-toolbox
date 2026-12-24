# asr-stream —— 本地实时语音识别（流式，sherpa-onnx）

**中文** · [English](README_EN.md)

把 sherpa-onnx 的**流式** Zipformer 包成一个只在本机监听的小 HTTP 服务，给如意工作台的麦克风**边说边出字**。
装好之后如意会自动发现并接入：输入框的麦克风从「按停顿切段、说完一句等一下出字」变成「说的同时字就在出」。

它管的是**第一遍**（立刻出字）。第二遍（句尾静默改错）由 [`asr-shim`](../asr-shim/)（Qwen3-ASR）或任何你在如意里配的
云端语音识别负责 —— 两个组件并存、互不依赖；只装本组件也能用，只是错字没人改。

- 只绑 `127.0.0.1`；音频只在内存里；日志不记文本。
- **CPU 推理、不用显卡、不用 torch**；模型启动即加载、常驻：约 0.3 GB 内存，装了整句识别模型的约 0.6 GB。
- 附件里的长录音会在 10 到 25 秒之间最安静的地方切开，一段段识别再接起来。要带时间的全文或字幕，用 [`audio-notes`](../audio-notes/)。
- 中英双语（缺省模型）；热词可配。如意会把「语音词库」里你自己的词在开会话时作为热词带过来。
  英文热词要按模型的 BPE 切：模型目录里得有 `bpe.vocab`（GitHub 包自带；HF 镜像装的重跑一次 `download-model.ps1` 会补），
  组件自己探测切词口径（`cjkchar+bpe`）并把英文转成模型词表的大写，缺了 `bpe.vocab` 只是英文热词不生效、中文照常。
  模型编不出来的热词（带数字、符号或生僻字的）会跳过，其余照常生效，日志只记跳过了几条。

## 三步装好

```powershell
cd <ruyi-toolbox>\asr-stream

# 1) 建环境、装 sherpa-onnx（PyPI 有 Windows 轮子，很快）
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1

# 2) 下模型（约 500 MB 的压缩包，用到的四个文件约 200 MB）并向如意登记
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1
#    大陆直连 GitHub 慢的话：
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1 -Source hf

# 3) 重启如意。设置 → 模型服务商 → 「实时识别」会自动选中它
```

需要 [uv](https://docs.astral.sh/uv/)。venv、模型都在本目录内，不进 git。

## 实测（2026-09-21，本机 CPU：AMD Ryzen 笔记本，2 线程）

模型 `sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20`（int8 编码器 182 MB）。样例是 Windows 语音合成造的 16 kHz 单声道 WAV。

| 量的是什么 | 实测 |
| --- | --- |
| 启动到 `/health` 就绪（含加载模型） | **2.1 s** |
| 每块 250 ms 音频的解码耗时 | **16–39 ms** |
| 5.43 s 中文，尽快送 | 端到端 0.56 s（＝ 22 块 × 解码）；逐字正确 |
| 18.9 s 中／英／中三句（各隔 1 s 静音），按真实时间送 | 三句各自在**句尾后约 1 s** 收口（端点规则 rule2 = 0.8 s + 一块粒度） |
| 英文那句 | `PLEASE REMIND ME TO REVIEW THE POOR REQUEST …`（全大写、无标点，「pull」听成「poor」—— 这就是第二遍要改的） |

### 换到 sherpa-onnx 2.0.4 前后对比（2026-12-23）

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

## 接口（「有会话的 HTTP」，不是 WebSocket）

| 路由 | 说明 |
| --- | --- |
| `GET /health` | `{ok, component:"ruyi-asr-stream", version, loaded, sessions, model}` |
| `POST /v1/stream/sessions` | 开会话 → `{id, sampleRate:16000}`；体可带 `{"hotwords":["…"]}`（≤ 200 条 × 40 字）；超 4 个活会话 → 429 |
| `POST /v1/stream/sessions/{id}/audio` | `Content-Type: audio/L16; rate=16000`，体 = 16 kHz 单声道 PCM16LE，单块 ≤ 1 MB → `{partial, finals:[{text,startMs,endMs}]}` |
| `POST /v1/stream/sessions/{id}/finish` | 冲尾巴、关会话 → `{finals}` |
| `DELETE /v1/stream/sessions/{id}` | 关会话 → 204 |
| `GET /v1/models` | 本进程提供的模型：流式那个（`capabilities:["asr-stream"]`）＋ 配了离线整句识别时再加一个（`["asr"]`） |
| `POST /v1/audio/transcriptions` | **131c**：离线整句识别（SenseVoice，CPU），OpenAI 形 multipart（`file` 必填，只认 **WAV**），→ `{text, language}`；没配 → 409 `offline_not_configured` |

会话 30 s 没音频自动关闭。`Host` 头不对、带 `Origin` 头一律 403（与 asr-shim 同一套闸）。

### 不要显卡的第二遍：SenseVoice（131c）

`download-model.ps1` 缺省会一并下载 SenseVoice-small int8（约 230 MB），登记时同时 `provides` `asr`——如意的「整段识别」候选里就多一个
本地、CPU、不装 torch 的选项，句尾自动改错不再非得有显卡。评测（52 号文 §4）：一句 4.5 s 音频 0.25 s，错字率比第一遍好 3–4 倍、
接近 Qwen3-ASR-0.6B。不想要：`-NoOffline`。它只认 WAV：附件里的 mp3／webm 请交给 asr-shim 或云端识别。

## 配置（全部走环境变量或命令行）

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

## 已知限制

1. 第一遍**没有标点、英文全大写**，专业词（如 pull request）容易听错 —— 都靠第二遍改。第二遍可以是本组件自带的 SenseVoice（131c）、asr-shim、云端识别，或如意里的「大模型改字」。
2. 嘈杂环境、方言、数字日期明显不如 Qwen3-ASR。换模型不解决（52 号文 §2：纯中文模型在夹英文术语的话上反而差，Paraformer 丢尾字）。
3. 只支持 sherpa-onnx 的流式 transducer 模型；Paraformer 流式版要改一行构造，先没做。
4. 离线整句识别只认 WAV（零第三方依赖）。

## 停用与卸载

如意设置页里停用；`.venv\Scripts\python.exe -m ruyi_asr_stream unregister` 撤销登记；删掉 `.venv` 与 `models` 即彻底卸载。
不写注册表、不设开机自启。

## 许可

本组件是 Apache-2.0。运行库：sherpa-onnx 2.x 为 Apache-2.0，其中的 ONNX Runtime 为 MIT，numpy 为 BSD-3-Clause。
模型由 `download-model.ps1` 从原站下载，不随本仓库分发，各自遵循原作者的许可；SenseVoice 使用 FunASR 模型许可 1.1，不是标准开源许可，使用和转发时要署名并保留模型名。
核对过哈希的精确版本见 [`requirements-win.txt`](requirements-win.txt)。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

不载真模型、不联网（后端可注入，测试用假的）。
