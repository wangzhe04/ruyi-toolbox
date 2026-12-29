# Live speech recognition (asr-stream, sherpa-onnx)

[中文](README.md) · **English**

It makes the microphone in Ruyi Workbench **show text while you speak**. The recognition runs on your own computer, without a graphics card.

## What it does

Once it is installed, Ruyi finds it and connects to it by itself. Before, the microphone in the input box showed text only after you finished a sentence and paused. Now the text appears while you speak.

- For example: click the microphone, say "There is a meeting at three this afternoon, please note it down", and watch the text appear.
- It recognises Chinese and English (default model).
- You can set hotwords (words you want it to get right first). Ruyi passes it your own words from "Voice vocabulary".
- If you install with the commands below, by default it also gets a model for whole sentences: after each sentence it listens again and quietly corrects mistakes.
- A long attached recording is cut at quiet places, recognised piece by piece and joined again. For the full text with times, or subtitles, use [long recordings to text](../audio-notes/README_EN.md).

This correcting step is called the second pass. Besides the whole-sentence model, it can be done by [local speech recognition](../asr-shim/README_EN.md), by a cloud speech recognition you set up in Ruyi, or by Ruyi's "LLM text correction". These components do not depend on each other. This one also works on its own, only then nothing corrects the mistakes.

## What it does not do

- The first pass, the text that appears while you speak, has **no punctuation, and English is all capitals**. Special terms such as "pull request" are easily misheard. The second pass has to fix these.
- In noisy places, with dialects, and with numbers and dates it is clearly worse than [local speech recognition](../asr-shim/README_EN.md).
- For attachments it reads only wav sound files. Give mp3 and webm to local speech recognition or to a cloud recognition.
- Hotwords with digits, symbols or rare characters may not be usable. They are skipped and the others still work.

## What you need

- A Windows computer. Only the processor is used, no graphics card.
- Memory: about 0.3 GB, or 0.6 GB with the model for whole sentences. It keeps this memory as long as it runs.
- Disk space: about 97 MB for the environment it runs in; about 200 MB for the files of the live model that are used (the archive downloaded by default is about 500 MB); about 230 MB for the model for whole sentences. If you use way 2 and download from GitHub, the files of the archives that are not used stay in `models` too, so it takes more; the command with `-Source hf` takes less.

## Installing

Installing needs a network connection for the downloads. Choose one of the two ways below.

### Way 1: the component manager (no commands to type)

Open the manager as [its guide](../manager/README_EN.md) describes, choose install or update, and reopen Ruyi when it is done.

### Way 2: commands

The ruyi-toolbox folder that you downloaded to your computer contains a folder `asr-stream`. Open it, right-click an empty place, and choose "Open in Terminal" (on Windows 10, hold Shift, right-click and choose "Open PowerShell window here"). The window that appears is called a terminal (the place where you type commands). For each step below, copy the command into it, press Enter, and wait until it has finished.

If you opened the terminal in another way, first type the line below to go into the folder. Replace `<ruyi-toolbox>` with the place of the ruyi-toolbox folder and keep the quotation marks:

```powershell
cd "<ruyi-toolbox>\asr-stream"
```

**Step 1: install the small tool uv.** uv is a small tool that helps to prepare the environment the program runs in ([official website](https://docs.astral.sh/uv/)). Skip this step if your computer already has it. If not, run the line below, then close the terminal and open a new one.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**Step 2: prepare the environment.** This step installs the recognition software, which is fast. The messages are in Chinese. If all went well, you see 「装好了。」 ("Installed."). The model is not downloaded yet, so you can also go on if you see 「装完了，但自检有问题（多半是还没下模型，见上面几行）。」 ("Installed, but the self-check found problems (mostly because the model is not downloaded yet, see the lines above).").

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

**Step 3: download the model and register with Ruyi.** Registering means writing a small file that tells Ruyi about this component. If all went well, you see at the end 「好了。如意下次启动就会自动发现并拉起它，输入框的麦克风会变成边说边出字。」 ("Done. Ruyi will find and start it the next time it starts, and the microphone will show text while you speak.").

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1
```

By default the model comes from GitHub (a site for program code outside China). If the download is very slow from mainland China, press Ctrl+C to stop it and use the line below, which downloads from a HuggingFace mirror (a copy of a model site that can be reached from mainland China):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1 -Source hf
```

If you do not want the model for whole sentences, add `-NoOffline` to the end of the command.

**Step 4: open Ruyi again.** Open the settings and choose "Speech recognition" under "Models & Services"; "Live recognition (text as you speak)" selects it automatically.

## Where your recordings and texts go

- The sound stays in memory and is recognised on this computer.
- The service only accepts connections from this computer (address `127.0.0.1`).
- The recognised text is handed to Ruyi. The log (the program's record of what it did) contains no text.
- If you choose a cloud speech recognition for the second pass, that step does not happen on this computer.
- Installing needs a network connection to download the software and the models.

## If something does not work

If you installed it with the component manager, open the manager: 2 (体检, check) says what is missing, and choosing 1 (安装或更新, install or update) again adds it.

The commands below are only for an installation with commands (way 2). Run them in a terminal opened in the `asr-stream` folder.

| What you see | What to do |
| --- | --- |
| The installation says uv was not found | Do step 1 above and open a new terminal |
| The model downloads very slowly or not at all | Run the command with `-Source hf` |
| No punctuation, English in capitals, special terms misheard | The first pass is like this; the second pass fixes it. You can also add the words you use often to Ruyi's "Voice vocabulary" |
| Chinese hotwords work, English hotwords have no effect | A file called `bpe.vocab` may be missing from the model folder. Running `download-model.ps1` again adds it |
| A message that the model for whole sentences is incomplete or could not be downloaded | Run the download command with `-Source hf` again |
| An mp3 or webm attachment is not recognised | This component reads only wav. Give it to local speech recognition or to a cloud recognition |

## Disabling and uninstalling

- **Switch it off**: disable it on Ruyi's settings page.
- **Installed with the component manager**: open the manager and choose 4 (卸载, remove). It also offers to only switch it off.
- **Installed with commands, revoke the registration**: run `.venv\Scripts\python.exe -m ruyi_asr_stream unregister` in a terminal.
- **Installed with commands, remove it completely**: do the step above, then delete the two folders `.venv` and `models` inside `asr-stream`.

This component does not write to the registry (where Windows keeps settings) and does not start with the computer.

---

## For developers

This component wraps sherpa-onnx's **streaming** Zipformer into a small HTTP service that listens only on localhost. It handles the first pass (immediate text). The second pass (correcting errors during end-of-sentence silence) is handled by this component's SenseVoice, by [`asr-shim`](../asr-shim/) (Qwen3-ASR) or by any cloud speech recognition configured in Ruyi; the two components coexist and do not depend on each other. The venv and model are in this directory and not in git.

### How it runs, and hotwords

- Binds only to `127.0.0.1`; audio stays in memory only; logs do not record text.
- **CPU inference, no GPU, no torch**; the model loads at startup and stays resident: about 0.3 GB of memory, or 0.6 GB with the model for whole sentences.
- A long attached recording is cut at the quietest place between 10 and 25 seconds, recognized piece by piece and joined again. For the full text with times, or subtitles, use [`audio-notes`](../audio-notes/).
- Chinese and English bilingual (default model); hotwords configurable. Ruyi passes your own words from "Voice vocabulary" as hotwords when opening a session.
  English hotwords must be split according to the model's BPE: the model directory must contain `bpe.vocab` (included in the GitHub package; if installed from the HF mirror, rerunning `download-model.ps1` once will add it), the component detects the tokenization mode (`cjkchar+bpe`) itself and converts English to uppercase in the model vocabulary; if `bpe.vocab` is missing, only English hotwords do not take effect, Chinese works as usual.
  Hotwords that the model cannot encode (with digits, symbols or rare characters) are skipped; the others work, and the log only says how many were skipped.

### API ("HTTP with sessions", not WebSocket)

| Route | Description |
| --- | --- |
| `GET /health` | `{ok, component:"ruyi-asr-stream", version, loaded, sessions, model}` |
| `POST /v1/stream/sessions` | Opens a session; returns `{id, sampleRate:16000}`; body may include `{"hotwords":["…"]}` (≤ 200 items × 40 characters); more than 4 active sessions returns 429 |
| `POST /v1/stream/sessions/{id}/audio` | `Content-Type: audio/L16; rate=16000`, body = 16 kHz mono PCM16LE, single chunk ≤ 1 MB; returns `{partial, finals:[{text,startMs,endMs}]}` |
| `POST /v1/stream/sessions/{id}/finish` | Flushes the tail and closes the session; returns `{finals}` |
| `DELETE /v1/stream/sessions/{id}` | Closes the session; returns 204 |
| `GET /v1/models` | Models provided by this process: the streaming one (`capabilities:["asr-stream"]`) plus one more when offline whole-sentence recognition is configured (`["asr"]`) |
| `POST /v1/audio/transcriptions` | **131c**: offline whole-sentence recognition (SenseVoice, CPU), OpenAI-style multipart (`file` required, accepts **WAV** only), returns `{text, language}`; not configured returns 409 `offline_not_configured` |

If a PCM WAV contains fewer samples than its header declares, the service returns HTTP 400 with `incomplete_audio`. Send the complete file again.

A session closes automatically after 30 s without audio. A wrong `Host` header or any `Origin` header always → 403 (same gate set as asr-shim).

#### Second pass without a GPU: SenseVoice (131c)

By default, `download-model.ps1` also downloads SenseVoice-small int8 (about 230 MB), and on registration it also `provides` `asr` — Ruyi's "whole-segment recognition" candidates then gain one local, CPU, no-torch option, and automatic end-of-sentence error correction no longer requires a GPU. Evaluation (document 52 §4): one 4.5 s audio sentence takes 0.25 s; character error rate is 3–4 times better than the first pass, close to Qwen3-ASR-0.6B. If you do not want it: `-NoOffline`. It accepts WAV only: hand mp3/webm in attachments to asr-shim or cloud recognition.

### Configuration (all via environment variables or command line)

| Environment variable | Default | Description |
| --- | --- | --- |
| `RUYI_ASR_STREAM_PORT` | `8791` | Listen port; Ruyi may choose another one and tell this service through it |
| `RUYI_ASR_STREAM_MODEL_DIR` | Empty (required) | sherpa-onnx streaming transducer model directory (containing `tokens.txt` and encoder/decoder/joiner onnx; prefer the int8 version for encoder and joiner) |
| `RUYI_ASR_STREAM_MODEL` | `zipformer-bilingual-zh-en` | Model name shown in Ruyi |
| `RUYI_ASR_STREAM_THREADS` | `2` | onnxruntime thread count |
| `RUYI_ASR_STREAM_RULE1_SEC` / `RULE2_SEC` / `RULE3_SEC` | `2.0` / `0.8` / `20` | Endpoint rules: silence with no speech yet / silence after speech / maximum single utterance |
| `RUYI_ASR_STREAM_HOTWORDS_FILE` | Empty | Hotword file (one per line; sherpa reads it as-is; write English in uppercase) |
| `RUYI_ASR_STREAM_DECODING` | `modified_beam_search` | **131a**: Default beam search (4 paths). In evaluation, 13% fewer character errors than greedy under noisy conditions, with unchanged time per chunk; set it to switch back to `greedy_search` |
| `RUYI_ASR_STREAM_OFFLINE_MODEL_DIR` | Empty | **131c**: SenseVoice directory (`tokens.txt` + `model(.int8).onnx`). If set, enables `/v1/audio/transcriptions` and also provides `asr` during registration |
| `RUYI_ASR_STREAM_OFFLINE_MODEL` / `OFFLINE_THREADS` | `sensevoice-small` / `2` | Offline model name shown in Ruyi / its thread count |
| `RUYI_ASR_STREAM_MAX_SESSIONS` / `IDLE_SEC` | `4` / `30` | Maximum concurrent sessions / idle reclaim |
| `RUYI_TOOLBOX_PARENT_PID` | Empty | Ruyi supplies this when launching: exit when the parent process is gone |

Subcommands: `register` / `unregister` / `doctor`. Troubleshooting: `scripts\start.ps1` starts in the foreground; `scripts\smoke.py <wav>` sends a segment of audio in chunks to see partial/final and elapsed time.

### Measured (2026-09-21, local CPU: AMD Ryzen laptop, 2 threads)

Model `sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20` (int8 encoder 182 MB). The sample is a 16 kHz mono WAV generated by Windows speech synthesis.

| What was measured | Measured |
| --- | --- |
| Startup to `/health` ready (including model loading) | **2.1 s** |
| Decode time per 250 ms audio chunk | **16–39 ms** |
| 5.43 s Chinese, sent as fast as possible | End-to-end 0.56 s (= 22 chunks × decode); every character correct |
| 18.9 s Chinese/English/Chinese, three sentences (each separated by 1 s of silence), sent in real time | Each of the three sentences closes **about 1 s after the sentence end** (endpoint rule rule2 = 0.8 s + one chunk granularity) |
| The English sentence | `PLEASE REMIND ME TO REVIEW THE POOR REQUEST …` (all uppercase, no punctuation, "pull" heard as "poor" — this is what the second pass needs to fix) |

#### Before and after the move to sherpa-onnx 2.0.4 (2026-12-23)

From 0.2.0 on, sherpa-onnx 2.0.4 or later is required. The old 1.x wheels contain espeak-ng, which is GPL-3.0; upstream removed it in 2.0.0.
We checked the Windows files of both versions: 1.13.8 has 50 `espeak_` functions, 2.0.4 has none.

Same PC (Ryzen 5 5500), same 14 recordings (103 s; 11 are samples that come with the models, 3 are Windows speech synthesis), two runs per version:

| What was measured | 1.13.8 | 2.0.4 |
| --- | --- | --- |
| Live text, sentence boundaries, results with hotwords, whole-sentence recognition | — | **identical** to the old version for all 14 recordings |
| Live decoding time ÷ audio length | 0.092 / 0.101 | 0.090 / 0.099 |
| Whole-sentence time ÷ audio length | 0.057 / 0.061 | 0.058 / 0.062 |
| Size of the virtual environment | 93 MB | 97 MB |

If you installed an older version, run `scripts\install.ps1` again to replace it. The old one keeps working, but do not pass it on to others. The packing tool leaves old wheels out and takes the new ones.

### Known limitations (technical details)

1. The first pass has **no punctuation and all English is uppercase**; technical terms (such as pull request) are easily misheard — all corrections rely on the second pass. The second pass can be the component's bundled SenseVoice (131c), asr-shim, cloud recognition, or Ruyi's "LLM text correction".
2. In noisy environments, dialects, and numbers and dates, it is clearly worse than Qwen3-ASR. Changing the model does not solve this (Document 52 §2: a pure Chinese model is worse on speech mixed with English terms; Paraformer drops trailing characters).
3. Supports only sherpa-onnx streaming transducer models; the streaming Paraformer version requires a one-line constructor change and has not been done yet.
4. Offline full-sentence recognition accepts only WAV (zero third-party dependencies).

### License

This component is Apache-2.0. Runtime libraries: sherpa-onnx 2.x is Apache-2.0 and contains ONNX Runtime, which is MIT; numpy is BSD-3-Clause.
`download-model.ps1` fetches the models from their original sites. They are not part of this repository and keep their own licenses. SenseVoice uses the FunASR Model License 1.1, which is not a standard open source license: name the source and keep the model name when you use it or pass it on.
[`requirements-win.txt`](requirements-win.txt) lists the exact versions with verified hashes.

### Testing

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

Does not load real models or access the network (the backend is injectable; tests use fakes).
