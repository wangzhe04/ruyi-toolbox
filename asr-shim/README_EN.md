# Local speech recognition (asr-shim, Qwen3-ASR)

[中文](README.md) · **English**

It lets Ruyi Workbench turn speech and recordings into text on your own computer. Recordings do not leave the computer and are not saved to disk.

## What it does

Once it is installed, **Ruyi Workbench finds it and connects to it by itself**. These three then use the recognition model on this computer (the model is the large set of data that does the recognising):

- The microphone in the input box. For example: click the microphone and say "There is a meeting at three this afternoon, please note it down."
- Audio attachments. For example: give Ruyi a wav recording as an attachment.
- Ruyi's transcription tool `audio_transcribe` (a tool is a function that Ruyi calls by itself during a conversation).

A long recording is cut into pieces at pauses, recognised piece by piece, and joined again.

## What it does not do

- It cannot read m4a, mp4 or webm sound files. It reads wav, flac and ogg, and in most cases mp3. When it cannot read a file, it asks you to convert it to wav.
- It does not show text while you are still speaking. The Ruyi microphone hands it the part you have said when you pause. For text while you speak, see [live speech recognition](../asr-stream/README_EN.md).
- Words can be wrong where a long recording is cut. This is more likely if somebody speaks for more than ten seconds or so without a pause, or if the noise is as loud as the speech.
- It recognises one piece at a time. Others wait in line.
- The words it recognises can be wrong. For example, in a test with computer-made English speech, "pull" was once heard as "poll".

## What you need

- A Windows computer.
- A separate graphics card is recommended. NVIDIA cards are detected automatically. Only some AMD cards work, and they need graphics driver 26.2.2 or later; the list of models is under "AMD GPUs" in "For developers" below.
- Graphics memory (the card's own memory): the default 0.6B model uses about 2 GB while recognising; the more accurate 1.7B model about 5 GB. After 10 idle minutes it gives the graphics memory back by itself. If the motion engine needs the card at the same time, both use it when there is memory for both; otherwise this component makes way (only with exactly one NVIDIA card; on AMD cards it always makes way). On a 24 GB card it still makes way at times, because the motion engine might add a large text model.
- Disk space: about 1.5 GB for the 0.6B model, and several GB more for the libraries (software packages the program needs).
- Memory: about 40 MB while it is running and has not recognised anything yet.
- It also runs without a usable graphics card, but much slower. Ruyi stops waiting after two minutes without a result. Such a computer is better served by the whole-sentence recognition in [live speech recognition](../asr-stream/README_EN.md): processor only, about a second per sentence.

## Installing

For now you have to install it once with the commands below. After that the [component manager](../manager/README_EN.md) can take it over, and then updates, rolls back and removes it. The reason is that the libraries of the graphics card version are several GB and are not in the manager's component pack.

Installing needs a network connection for the downloads.

### Open the window where you type commands

The ruyi-toolbox folder that you downloaded to your computer contains a folder `asr-shim`. Open it, right-click an empty place, and choose "Open in Terminal" (on Windows 10, hold Shift, right-click and choose "Open PowerShell window here"). The window that appears is called a terminal (the place where you type commands). For each step below, copy the command into it, press Enter, and wait until it has finished.

If you opened the terminal in another way, first type the line below to go into the folder. Replace `<clone directory>` with the place of the ruyi-toolbox folder and keep the quotation marks:

```powershell
cd "<clone directory>\asr-shim"
```

### Step 1: install the small tool uv

uv is a small tool that helps to prepare the environment the program runs in ([official website](https://docs.astral.sh/uv/)). Skip this step if your computer already has it. If not, run the line below, then close the terminal and open a new one.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

You do not need to install ffmpeg (a program for sound and video), and the Python already on your computer is not touched.

### Step 2: prepare the environment

This step installs the libraries that suit your graphics card, and checks itself at the end. The messages are in Chinese. If all went well, you see 「装好了。」 ("Installed.") at the end. If you see 「装完了，但自检有问题」 ("Installed, but the self-check found problems"), read the reason in the lines above it.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

### Step 3: download the model and register with Ruyi

Registering means writing a small file that tells Ruyi about this component. By default the model, about 1.5 GB, comes from ModelScope (a model download site that is fast in mainland China). If all went well, you see 「好了。如意下次启动就会自动发现并拉起它。」 ("Done. Ruyi will find and start it the next time it starts.") at the end.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\download-model.ps1
```

### Step 4: open Ruyi again

Ruyi finds it, starts it and sets up speech recognition by itself, and tells you "Found and connected an add-on: 本地语音识别（Qwen3-ASR）" (local speech recognition). You do not need to enter any address.

### To check first that it runs (optional)

Close Ruyi first: while it is open, it has already started this service. Then run the line below to start the recognition service. Keep the window open; press Ctrl+C to stop.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

When it has started, open a second terminal and run the line below. An answer with `"ok": true` means the service is fine.

```powershell
curl.exe http://127.0.0.1:8790/health
```

### Handing it to the component manager (optional)

Open the manager as [its guide](../manager/README_EN.md) describes and choose install or update. Your old folder is not touched. If the model and the libraries are exactly the same, they are used as they are, without downloading again.

From then on, update and remove it in the manager. Do not run the `download-model.ps1` here again: it points the registration back to the old folder.

### A computer without a network

You can use the [portable distribution](public/README_EN.md): prepare it on a computer with a network and move the whole folder.

## Where your recordings and texts go

- Recordings are processed on this computer only. They stay in memory and are not saved to disk.
- The service only accepts connections from this computer (address `127.0.0.1`). There is no switch that lets other computers connect.
- The recognised text is handed to Ruyi. If your chat uses a cloud model, Ruyi sends the text to it together with what you write.
- The log (the program's record of what it did) contains no transcribed text and no file names.
- Installing needs a network connection to download the libraries and the model.

## If something does not work

Run the commands below in a terminal opened in the `asr-shim` folder.

| What you see | What to do |
| --- | --- |
| Ruyi does not find it | Run `download-model.ps1` from step 3 again, then reopen Ruyi. A model that is already there is not downloaded again |
| The installation says uv was not found | Do step 1 above and open a new terminal |
| After an update, voice input stops working while privacy protection is on | Run the command of step 3 again to register again |
| Registering says the self-check failed | It names each check that failed. Fix them and run step 3 again |
| Starting by hand says the port cannot be used | The port (a number that programs use to connect to each other) is already in use, most likely because Ruyi started the same service. Close Ruyi and try again. If that does not help, run `$env:RUYI_ASR_PORT=8795` first, then start |
| Transcribing is very slow, tens of seconds | Probably the graphics card is not used. Run `.\.venv\Scripts\python.exe -m ruyi_asr_shim doctor` and see which device it will use (「会用的设备」) and why the card is not used |
| You installed the AMD version and the card cannot be used | Close Ruyi, then run `powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Gpu cpu -Recreate` to install the processor-only version instead. The model is not downloaded again |
| A message that the audio format cannot be decoded (415) | Convert the recording to wav |
| The first transcription takes more than ten seconds | Normal: the model is being loaded. After that it takes about half a second on an NVIDIA card |
| Ruyi has closed but the graphics memory is still in use | This should not happen. Keep the log shown in the terminal |

## Disabling and uninstalling

- **Switch it off for a while**: turn this component off on Ruyi's settings page.
- **Stop Ruyi from managing it**: run `.venv\Scripts\python.exe -m ruyi_asr_shim unregister` in a terminal. It deletes the registration file.
- **Remove it completely**: do the step above, then delete the two folders `.venv` and `models` inside `asr-shim`.

This component does not write to the registry (where Windows keeps settings) and does not start with the computer. Outside its installation folder it leaves the one registration file and a few empty files in `%USERPROFILE%\.ruyi-toolbox\compute-v1`, which it uses to queue for the graphics card. uv and the model download tool, used while installing, also keep caches in your user folder.

---

## For developers

This component packages **Qwen3-ASR** as an OpenAI-compatible transcription service that listens only on the local machine (`POST /v1/audio/transcriptions`, Whisper-shaped).

If a PCM WAV contains fewer samples than its header declares, the service returns HTTP 400 with `incomplete_audio`. Send the complete file again.

- Binds only to `127.0.0.1`. There is no switch to rebind to `0.0.0.0`.
- The model **lazy-loads** (loads only on the first transcription) + **idle-unloads** (by default, after 600 seconds with no requests, VRAM is released).
- Logs record metadata only.
- The venv, model, and sample audio are all in this directory and are not checked into git.

### To connect manually (without auto-discovery)

If Ruyi did not connect this component by itself, you can enter it yourself. In Ruyi's "provider" section, add an OpenAI-compatible provider:

| What to fill in | Value |
| --- | --- |
| Address baseUrl | `http://127.0.0.1:8790/v1` (without `/v1` is also fine; Ruyi adds it itself) |
| API Key | Leave blank |
| Model | `qwen3-asr-0.6b` (for auto registration, you can select `qwen3-asr-auto` / `qwen3-asr-0.6b` / `qwen3-asr-1.7b`) |
| Interface type / protocol | **Standard (OpenAI, Whisper and similar)**; do not select "Chat-based" |

Then, in speech recognition settings, select this provider + this model.

### Portable distribution and packaging

On Windows x64, you can prepare the [portable distribution](public/README_EN.md) online and move the whole directory to an offline computer. The packaging command is `python asr-shim/public/build.py <output directory>`, run from the repository root. It requires uv 0.12.2 and Python 3.11+. Dependencies are locked to Windows x64 wheels for CPython 3.11. The CUDA 12.8 runtime uses a separate PyTorch checksum.

### Ruyi HyperLink v1

Starting with 0.2.0, it shares the [local GPU queue](../docs/11-ruyi-compute_EN.md) with Motion Engine. `compute` in `GET /health` shows the current holder, wait count, VRAM estimate, and handoff count. When it detects queued tasks, ASR proactively unloads after the current transcription finishes, including when the idle timer is set to zero. From 0.2.6 on, on a computer with exactly one NVIDIA card and memory for both, it keeps the model. A request may carry `X-Ruyi-No-Room` and then waits 0.3 seconds for the card at most when there is no room: `refuse` gets 503 `no_room`, `processor` uses the processor at once (on AMD cards it waits for the card as before). `POST /v1/unload` can also abort GPU requests that are still queued.

The workbench's `audio_transcribe` can send `X-Ruyi-HyperLink: 1` to a running local Toolbox ASR. Normal JSON and verbose_json transcription results add `rlink`; old clients, unsupported versions, and plain-text responses remain unchanged. An unupgraded service can still transcribe; the workbench only records a locally computed digest and explicitly marks the missing timing information.

- `schema=ruyi.hyperlink.v1`, `profile=asr`. The source digest corresponds to the file bytes uploaded in this request, and the artifact digest corresponds to the UTF-8 bytes of the result `text`. The workbench recomputes both SHA-256 digests itself.
- `timeline.durationMs` is the decoded audio length. Each segment `[startMs, endMs)` is a model input window; `[startByte, endByte)` points to that segment's UTF-8 bytes in the transcription text; the space added between two segments belongs to neither. Silent segments can correspond to empty text. A window does not represent the exact start or end time of a word or sentence.
- The receipt holds at most 128 segments. For longer recordings (from about 45 minutes) neighbouring windows are recorded as one segment; the text is not affected.
- If there are no usable windows, or millisecond rounding produces a zero-width window, the timing precision is `unavailable`. The workbench refuses metadata with inconsistent source, text, or time ranges.
- Setting `RUYI_HYPERLINK=0` in the workbench startup environment restores the original calls.

For an offline test, use `scripts/make-sample.ps1` in this directory to generate synthetic speech, build the new workbench, and run the following command. The script uses a temporary user directory, a temporary registration, and the local CPU, and checks the transcription results from legacy requests and native tools. You can add a legacy asr-shim source directory at the end to verify the compatibility path.

```powershell
node scripts/verify-hyperlink.cjs ../../ruyi-workbench-oss .venv/Scripts/python.exe models/Qwen3-ASR-0.6B-hf samples/sample.wav
```

For the HyperLink 2.0 offline joint test, you can append `--current-shim <current component directory> --sync <independent test registration directory> <single-master job ID> <corresponding subtitles.srt> <motion source frame list>` after the above parameters. Use only trusted local test registrations and synthetic audio. The directory should contain `components/kimodo.json`. The primary motion and WAV must be the same length. Each subtitle start corresponds to one source frame; for example, pass `0,56,107,159,226` for a 9.4-second sample at 30 fps with 282 frames. The workbench loads the local transcription service, checks an existing Motion job read-only, records four layers: audio, transcription, subtitles, and motion. In a temporary project it first introduces a 125 ms offset and then aligns it. It also tests conflicting points, duplicate submissions, and legacy version read-back. Logs contain only timing, digests, and check results. Subtitles come from annotation; recognition windows are not treated as word timestamps.

On a short PCM sample with clear silent gaps, you can also add \`--sound-ms=33\` to independently create a two-layer track with only WAV and motion. The program checks the number of active segments, the deviation of each onset from the annotated frames, and the result recomputed after approval. 33 milliseconds is only the comparison tolerance chosen for this sample. It cannot verify word meaning, speaker, or speech accent.

### Configuration (everything goes through environment variables or the command line; the Ruyi data directory is not read)

| Environment variable | Default | Description |
| --- | --- | --- |
| `RUYI_ASR_PORT` | `8790` | Listening port. **Ruyi may choose another port and tell this service through this variable; use that one.** |
| `RUYI_ASR_MODEL_DIR` | empty | Local model directory. If not set, it tries to download from the network (may be very slow in mainland China). |
| `RUYI_ASR_MODEL` | `qwen3-asr-0.6b` | Also `qwen3-asr-1.7b`, or **`auto`** (see next row). This is the model name to enter in Ruyi (shown as `qwen3-asr-auto` when auto). |
| `RUYI_ASR_MODELS_ROOT` | empty | Used with `RUYI_ASR_MODEL=auto`: the `models` directory. By default, `download-model.ps1` registers it this way, and lists every installed size (0.6B/1.7B) in the directory in the registration file's `provides[0].models`, so each can be selected in Ruyi's speech settings: **auto uses the one using the least VRAM by default (0.6B)**. For better accuracy, select `qwen3-asr-1.7b` in Ruyi (about 5 GB VRAM). Whichever one the `model` field in a transcription request names is loaded (when changing sizes, unload the old one before loading the new one; at most one in VRAM). `/health` reports the actually loaded one in `resolvedModel` and the selectable list in `models`. After downloading a new size, rerun `download-model.ps1` (it re-registers). |
| `RUYI_ASR_AUTO_PREFER` | `small` | Which one auto picks: `small` the one using the least VRAM; `large` picks the largest that fits based on free VRAM (1.7B needs about 4.8 GB free, 0.6B about 2.2 GB; with no GPU, pick the smallest). |
| `RUYI_ASR_IDLE_UNLOAD_SEC` | `600` | How many seconds idle before unloading the model. Set to 0 to turn off timed unloading. When the GPU queue has waiters and there is no memory for both, it still yields proactively, and manual `POST /v1/unload` also unloads. A model that falls back to CPU because it cannot get the GPU in the queue unloads automatically after the GPU has been idle for 5 consecutive seconds, and the next request uses the GPU again. |
| `RUYI_ASR_DEVICE` | `auto` | `auto` / `cuda` / `amd`(=`rocm`) / `xpu` / `mps` / `directml` / `cpu`. See below. |
| `RUYI_ASR_DTYPE` | `auto` | `auto` / `bfloat16` / `float16` / `float32`. |
| `RUYI_ASR_GPU_SHARE` | `1` | Use the card together with the motion engine when there is memory for both. 0: the rules of 0.2.5, it yields to everybody who queues. Only matters with exactly one NVIDIA card. |
| `RUYI_ASR_GPU_WAIT_SEC` | `10` | How many seconds to wait for the card at most before using the processor. A request with `X-Ruyi-No-Room` waits 0.3 seconds at most; on AMD cards only with `refuse`. |
| `RUYI_ASR_LOG_LEVEL` | `INFO` | |
| `RUYI_TOOLBOX_PARENT_PID` | empty | Given by Ruyi when it launches this service. If given, check every 3 seconds whether the parent process is still there; if not, exit cleanly on its own. |

The command line works too: `python -m ruyi_asr_shim --port 8795 --idle-unload-sec 60`.
Three other subcommands: `register` / `unregister` / `doctor` (`doctor` prints an environment self-check and is the **only** entry point of the service process that imports torch on its own; before it writes the registration, `register` starts the registered interpreter in a separate process and imports numpy, transformers and torch there, to be sure that they are installed).

### GPU acceleration

Devices are tried **one tier at a time, going down**; if any tier fails to initialize, it automatically drops to the next tier and explains the reason on stderr.
**A broken GPU backend will never keep the whole service from starting**—at worst it falls back to CPU and keeps working.

The order is: `cuda/rocm`, `xpu`, `mps`, `directml`, `cpu`.

#### NVIDIA cards (verified on a real machine here)

`scripts\install.ps1` automatically detects the card and installs the **cu128** build. RTX 50 series is Blackwell (sm_120),
and **requires cu128 or newer**; old cu121/cu124 wheels will not start on this card.

#### AMD GPUs — verified on real hardware on an RX 7650 GRE (2026-09-24)

Use the **official AMD ROCm on Windows** wheels. The good news is that the code does not need to be forked: on this path `torch.cuda.is_available()` is `True` and the device string is still `"cuda"`, so it falls into **Tier 1**; the only difference is that `/health` and the logs truthfully show `rocm` instead of `cuda`.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Gpu amd
```

Prerequisites (AMD's official documentation wording; if installation fails, the official page takes precedence):

- **Python 3.12** — AMD's Windows wheels are only `cp312`; there are no 3.11/3.13 wheels. (This shim defaults to 3.12.)
- **GPU driver 26.2.2 or later.**
- The GPU is on AMD's Windows support list: RX 9070 / 9070 XT / 9060 XT, Radeon AI PRO R9700, RX 7900 XTX, RX 7700, PRO W7900, or a gfx1150/1151 APU such as Ryzen AI Max+ 395. **The 780M (gfx1103) is not on AMD's official support list** (AMD documentation and the ROCm/TheRock list disagree). **Tested: the RX 7650 GRE (gfx1102) is also not on the list, but it runs** (see the test below); the RDNA3 7600/7600 XT are likely the same, but have not been tested.
- The dtype defaults to **float16**, not bfloat16: AMD's Windows support matrix only commits to FP16 (RDNA4 adds FP8), makes no mention of BF16 anywhere, and there are bf16-related crash reports on gfx1100. To try it: `RUYI_ASR_DTYPE=bfloat16`. Tested on gfx1102: bf16 runs and gives the same result, but is about 30% slower when warm (0.80 s vs. 0.61 s), so the default is unchanged.

Official installation page: <https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/windows/install-pytorch.html>

##### AMD measured results (2026-09-24, real run on this machine)

Machine: **AMD Radeon RX 7650 GRE 8 GB** (gfx1102, RDNA3), Ryzen 5 5500, driver 32.0.31041.1004,
Python 3.12.10, `torch 2.9.1+rocm7.2.1` (HIP 7.2.53211), ROCm SDK 7.2.1, `transformers 5.17.0`.
Start it via `run` in the registration file (= what Ruyi does), with the sample audio from the NVIDIA section above.

| What was measured | Measured |
| --- | --- |
| Startup to `/health` ready | **0.57 s**; idle uses no VRAM (0 MB) |
| First request (including 10.7 s load) | **15.1 s** |
| Warm · Chinese 5.43 s | **0.61 – 0.72 s**, character-for-character correct |
| Warm · English 6.03 s | **0.80 – 0.87 s** (likewise hears pull as poll) |
| Warm · Chinese + `language=zh` + hotwords | **0.50 – 0.51 s** |
| Long audio 45.8 s (split into 2 segments) | **25.7 s** the first time on this machine, then **4.3 – 4.9 s** (also after restarting the process; see item 2 below) |
| First request after unload and reload | **3.3 s** (2.7 s load) |
| Switch to 1.7B (request includes `model`) | First request **7.9 s** (7.1 s load), then Chinese 0.63 – 0.67 s, English 0.80 – 0.88 s |
| Process VRAM | 0.6B **≈ 2.1 GB** (2.3 GB after long audio); 1.7B **≈ 4.8 GB**. An 8 GB card fits both |
| Kill the "parent process" while the model holds VRAM | Exits on its own after **3.7 s**, exit code 0; whole-card VRAM returns from 3971 MB to 1498 MB (= baseline), no orphan left |

**Things that differ from NVIDIA and that you should know:**

1. **After `/v1/unload`, the process still holds about 1.1 – 1.5 GB of VRAM.** The PyTorch layer has returned its share cleanly
   (reserved drops from 1644 MB to 108 MB); the rest is held by the HIP runtime on Windows and not returned to the driver.
   It is not a leak: reloading reuses this block (switching size or reloading does not make it grow); **it is all returned when the process exits** (the watchdog measurement returns to baseline).
   For comparison: on NVIDIA, only about 240 MB of CUDA context remains after unload. If VRAM is tight, only exiting the process gets it all back (Ruyi reclaims it on exit).
2. **Audio of a new length is slower the first time on a machine.** ROCm has to prepare a kernel on the spot the first time it sees a tensor shape:
   45.8 s long audio takes 25.7 s the first time, then 4.3 – 4.9 s. Prepared kernels are cached on disk, **so no new preparation is needed after restarting the process**
   (in the second round, the same long audio took 4.9 s straight away in a new process, and the cold-start first request also dropped from 15.1 s to 12.5 s).
3. **There are two kinds of noise in stderr; ignore them**:
   - `Claude: Unknown command line argument '…offload-arch.exe'` — when the install path contains spaces (such as `Claude Code`),
     `os.execv`, used by the ROCm SDK to probe the GPU model, does not quote paths with spaces on Windows. After the probe fails it falls back to the installed set of libraries;
     inference is not affected. Install to a path without spaces and this line does not appear.
   - `Flash/Mem Efficient attention on Current AMD GPU is still experimental` — PyTorch automatically falls back to the standard attention implementation; results are not affected.

**Not verified**: this time `install.ps1 -Gpu amd` was not rerun (the environment used for the measurements matches the versions pinned by the script item by item: four ROCm SDK 7.2.1 packages +
`torch 2.9.1+rocm7.2.1`); AMD's **Offline Packaging** (`tools/package-bundle.ps1` with ROCm dependencies) has not been installed on an AMD target machine;
other cards in the support list, RDNA4, and APUs were not tested. If the card is not in the support list and will not run, use CPU (see below); do not keep fighting with the AMD GPU.

#### Why torch-directml is not recommended

It pins torch to `torch==2.4.1`, while transformers 5.x requires `torch>=2.5` — **pip cannot resolve it at all**;
Microsoft itself writes "in maintenance mode" at the top of the DirectML README; and bfloat16 is explicitly unsupported.
That option is still in the code (in case you have a working environment of your own), but **the install script does not install it**.
See [`docs/backend-notes.md` §8](docs/backend-notes.md) for details.

#### No usable GPU: CPU

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Gpu cpu
```

If you installed the version for AMD cards and the card cannot be used, close Ruyi, then run the command above with `-Recreate` added at the end.

It runs, but much slower, and the startup log says so. The speed of this installation has not been measured. Ruyi stops waiting after two minutes, so on a PC without a graphics card the whole-sentence recognition of [`asr-stream`](../asr-stream/) is the better choice: processor only, about a second per sentence.

**If you installed the version for AMD cards and the card cannot be used, install again with the command above.** That build of torch has no math library for the processor: measured in December 2026 with the card hidden, a sentence of 7.5 seconds took almost four minutes.

### Actual measurements (2026-09-21, real run on an NVIDIA GPU)

AMD GPU measurements are in the "AMD GPUs" section under "GPU acceleration" above.

Machine: Windows 11, **RTX 5080 Laptop 16 GB** (Blackwell sm_120), Python 3.12.11,
`torch 2.11.0+cu128`, `transformers 5.17.0`, `soundfile 0.14.0` (libsndfile 1.2.2).
Model `Qwen/Qwen3-ASR-0.6B-hf`, 1.5 GB on disk (`model.safetensors` 1,564,928,088 bytes).
The sample audio is a 16 kHz mono WAV generated by Windows built-in speech synthesis (`scripts\make-sample.ps1`).

#### Idle (process is up, no one has spoken yet)

| What is measured | Measurement |
| --- | --- |
| Resident memory (working set) | **35.1 MB**, plus the 5.1 MB launcher shell of `.venv\Scripts\python.exe` ≈ **40 MB** |
| Is torch loaded? | **No** — not a single `torch*.dll` / `cudnn` / `cublas` in the process; only 53 modules loaded in total |
| VRAM usage | **0** — model is not loaded, does not touch the GPU |
| Health probe | `GET /health` returns 200, **does not trigger loading** |

(`PrivateMemorySize64` shows around 760 MB; that is virtual commit, not resident memory. Do not be alarmed by it.)

#### Transcription time

| Scenario | Audio duration | End to end |
| --- | --- | --- |
| First request (including loading), just installed, file cache cold | 5.43 s | **15.6 s** (of which model loading 14.5 s) |
| First request (including loading), file cache warm | 5.43 s | **5.7 s** (of which model loading 4.8 s) |
| First request after idle unload and reload | 5.43 s | **2.6 s** (of which model loading 2.0 s) |
| Warm · Chinese | 5.43 s | **0.45 – 0.47 s** |
| Warm · English | 6.03 s | **0.60 – 0.62 s** |
| Warm · Chinese + specified `language=zh` + hotwords | 5.43 s | **0.36 – 0.38 s** |
| Warm · long audio (automatically split into 2 segments) | 39.0 s | **3.45 – 4.48 s** |

That is about **10–16x real time** in the warm state. The Ruyi microphone path is 2–30 seconds per segment, one request per segment, so from the end of a passage to text output is basically on the half-second scale — provided the model is already loaded.

#### VRAM

| Time | `nvidia-smi` whole machine | This process's portion |
| --- | --- | --- |
| Model not loaded | 1.35 GB (occupied by other programs, baseline) | 0 |
| After model loading | 3.16 GB | **≈ 1.8 GB** |
| Reported by torch itself | — | allocated 1495 MB, peak 1561 MB, reserved 1640 MB |

**Idle unload actual measurement** (set `RUYI_ASR_IDLE_UNLOAD_SEC` to 45 seconds to test):
At 45–50 seconds after the last request, `/health` `loaded` changes back to `false`,
`nvidia-smi` drops from **3211 MiB to 1591 MiB — returns about 1.62 GB**.
The remaining ~240 MB is the CUDA context itself; it is returned only at process exit. This is normal PyTorch behavior, not a leak.
After unload, the next request reloads automatically (measured 2.6 s).

#### Accuracy (only two samples, not an evaluation)

- Chinese “Hello, there is a meeting at three this afternoon. Please note it down for me.” — **word-for-word correct**.
- English “Please remind me to review the **pull** request before the meeting at three o'clock.”
  — transcribed as “...review the **poll** request...”. Accent issue in the synthetic speech, not a configuration issue;
  a real person speaking or passing hotwords via `prompt` (`prompt=pull request`) can improve it.
- The 39-second long audio, split into 2 segments: back then (before 0.2.5) **a character was swallowed at the cut**: 「另外提醒一下」 ("one more reminder") became 「另外提。请一下」 (the character 醒 was lost).
  The cut now falls into a pause; see the first item in "Known limitations (technical details)" below.

#### Other tests run

| What was verified | Result |
| --- | --- |
| Starting only with the `run` from the registration file (command+args+cwd+env) + `RUYI_ASR_PORT` (= what Ruyi does) | Starts; health probe passes in **0.53 s**, `component` matches |
| Watchdog self-exit after killing the "parent process" (model not loaded) | exits by itself after **3.31 s**, exit code 0 |
| Watchdog self-exit after killing the "parent process" (**model is holding 1.8 GB VRAM**) | exits after **4.01 s**, exit code 0; 3 seconds later `nvidia-smi` goes from 3166 MiB back to 1360 MiB, **returns 1806 MiB**, exactly back to baseline — no VRAM-holding orphan |
| Port already in use | **exits immediately, exit code 2**, stderr gives a plain-language message telling you how to change the port |
| Any transcription text/file names in logs? | **No**. Only metadata such as `bytes= audio_s= dur_ms= lang= text_len=` |
| Temporary directory residue | **None**. Audio is decoded entirely in memory and never written to disk |

### Known limitations (technical details)

1. **Audio longer than 28 seconds is split into segments.** The Qwen3-ASR audio encoder window is 30 seconds. This shim cuts a long recording into pieces of 10 to 28 seconds (the last one can be as short as 5), transcribes them in order, and joins the text. Since 0.2.5 it cuts at the longest pause in that stretch, mostly where a sentence ends. Before, it cut blindly every 28 seconds, which turned 「请大家看一下第二页的表格」 ("please look at the table on page two") into 「第二。页的表格」, with a full stop in the middle. Measured on synthetic speech, some of it noisy and some almost without pauses. With the 0.6B model, eight recordings of 25 minutes in all: 31 of 51 cuts fell into the middle of a clause before, none of 61 now; of 5,870 characters or words, 43 were wrong, missing or extra before, and 19 now. With the 1.7B model, four of them: 13 of 25 cuts before, none of 32 now, and 6 wrong characters before, 1 now. Where a cut falls on a comma, the comma becomes a full stop; that was so at 17 of the 61. Long recordings of real people were not measured. If somebody speaks for more than ten seconds or so without any pause, or the noise is as loud as the speech, a cut can still fall into a word. The Ruyi microphone path splits by pause (2–30 seconds) and mostly does not reach this branch; long audio attachments do.
2. **m4a / mp4 / webm cannot be decoded; it returns 415.** This machine has no ffmpeg, and this shim does not install system-level software. Decodable formats are **wav / flac / ogg**, and in most cases **mp3** (via the libsndfile bundled with soundfile; this machine has 1.2.2 with MPEG decoding). When it cannot decode, it returns a plain-language message telling you to convert to wav. **The microphone path (16 kHz mono WAV) is the guaranteed primary path**; it does not even need soundfile and can be decoded with the standard library.
3. **The response body has no `usage`.** Local inference has no trustworthy token accounting; making one up is worse than not reporting it. Ruyi estimates by byte count on its side and marks `estimated: true` in its ledger.
4. **When the language is forced, the response body has no `language` field.** This is the model's own behavior (once you specify it, it no longer reports it itself); Ruyi tolerates missing `language`.
5. **No streaming** (no WebSocket to output text while recording). Ruyi already uses "splitting by pause" to output text while speaking.
6. **Does not support the `input_audio` form of `/v1/chat/completions`** (Ruyi's "conversational" protocol). Requests to it return 404.
7. **One segment is transcribed at a time** (one lock, serial). Concurrent requests queue and do not run in parallel — 0.6B on this card is far faster than real time; concurrency brings no benefit, only VRAM risk.

### Troubleshooting (technical details)

| Symptom | Likely cause |
| --- | --- |
| Ruyi does not discover it | Is the registration file present? `type %USERPROFILE%\.ruyi-toolbox\components\asr-shim.json`. If not, run `download-model.ps1`, or manually run `python -m ruyi_asr_shim register --model-dir <model directory>` |
| After a code update, voice input stops working while privacy protection is on | Register again: run `download-model.ps1` once more (a model that is already there is not downloaded again), or the `register` command of the row above. The registration has to contain `sendsOut`, and its version has to match the running one |
| `register` says the self-check failed | It tells you item by item which check fails (model directory missing / no weights, weights of 0 bytes or missing shards / missing tokenizer files / wrong working directory / dependencies that the interpreter cannot import). **If the self-check fails, it must never write the registration file** — the file's existence means Ruyi will execute it |
| Fails to start; says the port is unavailable | The port is in use. Use `RUYI_ASR_PORT=8795` to choose another. Ruyi picks a free port itself; this issue occurs only when starting manually |
| Transcription is very slow (tens of seconds) | It is using the CPU. Run `python -m ruyi_asr_shim doctor` to see what the "device it will use" is and why the GPU is not used |
| Returns 415 | Audio format cannot be decoded (m4a/webm). Convert to wav |
| Returns 403 | The `Host` header is not `127.0.0.1:<port>` / `localhost:<port>`, or the request includes an `Origin` header. This is a gate that prevents browsers from making cross-site requests to local ports; it will not be relaxed |
| The first transcription waits more than ten seconds | Normal; it is loading the model (measured 14.5 s with a cold file cache). After that it is around half a second. If you do not want to wait, set `RUYI_ASR_IDLE_UNLOAD_SEC=0` to keep it resident |
| Ruyi has exited but VRAM is still occupied | This should not happen — there is a parent-process watchdog. If it does happen, keep the stderr log |

### Run tests yourself

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

**Does not load a real model, does not need a GPU, and does not use the network** (the engine is injectable; tests use a fake backend).

### More

- [`docs/backend-notes.md`](docs/backend-notes.md) — verification notes on the real Qwen3-ASR API, dependency versions, and AMD acceleration (with sources and dates)
- [`../docs/00-component-registry.md`](../docs/00-component-registry_EN.md) — how a component registers itself with Ruyi
- [`../docs/01-asr-shim-plan.md`](../docs/01-asr-shim-plan.md) — the plan and assignment sheet for this component
