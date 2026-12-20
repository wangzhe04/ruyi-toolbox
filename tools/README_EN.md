# tools/ — Packaging and Migration

[中文](README.md) · **English**

Installed ruyi-toolbox components may need to move to another machine (OS reinstall, new computer, give someone a ready-to-use copy). You do not need to type `install.ps1` / `download-model.ps1` for every component: `package-bundle.ps1` packages your selected components (optionally with already downloaded models; optionally with the Python dependency libraries needed to set up the environment) into an archive; on the new machine, extract it and double-click "Install and Connect to Ruyi.cmd" inside. If models and dependency libraries are both included, the entire setup on the target machine needs no internet access—suitable for installing on machines that cannot access the internet; see "Offline Dependency Libraries" below.

## Package on This Machine

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\package-bundle.ps1
```

Running it directly with no arguments opens a window: one block per component, with checkboxes for whether to package it and whether to also package already downloaded models (large components—such as local speech recognition—can save downloading several GB of models again on the new machine); below is a separate "Package Dependency Libraries (Fully Offline Installation)" checkbox (see "Offline Dependency Libraries" below; for components with GPU variant selection—currently only asr-shim—checking it also shows an extra drop-down to choose the CPU/NVIDIA build of PyTorch); below that, select the output directory and archive name, click "Start Packaging"; the log scrolls in real time, and when complete you can directly "Open Output Directory". You can also double-click `Package Extension Components.cmd`; the effect is the same.

For scripts/CI (no window):

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\package-bundle.ps1 `
    -Components asr-shim,asr-stream `
    -Models "asr-shim=qwen3-asr-0.6b;asr-stream=streaming:sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20,offline:sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17" `
    -OfflineDeps "asr-shim=cpu;asr-stream=1" `
    -OutputDir dist -ZipName my-bundle
```

- `-Components`: Comma-separated component IDs (if not given, it errors and lists what can be packaged; you can also see them with `ls` in the root directory).
- `-Models`: Optional. One section per component, separated by semicolons:
  - "Multi-size" components (for example asr-shim): `component-id=sizeKey1,sizeKey2` (comma-separated; you can select multiple—`auto` mode lists each one for the user to choose in Ruyi).
  - "Streaming + Offline two-slot" components (for example asr-stream): `component-id=streaming:directoryName,offline:directoryName` (if a slot is not given, that model is not included).
  - Not giving the `-Models` section for a component = no models included; the target machine downloads them over the internet automatically (same as a fresh install).
- `-OfflineDeps`: Optional, see the "Offline Dependency Libraries" section below. One section per component, separated by semicolons, `component-id=value`: for components without GPU variant selection, any non-empty value (for example `1`) is fine; for components with GPU variant selection (currently only asr-shim), give `nvidia`, `amd`, or `cpu` (whichever is installed in the local venv, that one does not need to be downloaded). Not giving the `-OfflineDeps` section for a component = its dependency libraries are not packaged, and the target machine still needs internet for the environment setup step.
- `-IncludeTests`: Package `tests/` as well (generally not needed).
- `-KeepStagingDir`: After zipping, also leave the unpacked copy directory in the output directory, so you can inspect it yourself before packaging.

This packaging step runs only on **this** machine; the output is a self-contained `.zip`, and the target machine does not need to install the ruyi-toolbox repository itself.

## Adding Models: Incremental Model Package

After Qwen3-ASR is installed and registered on the target computer, you can add only 1.7B: open the packager, select only the Qwen3-ASR component and the 1.7B model, check "Incremental Model Package", and clear "Package Dependency Libraries" and "Include Test Code". Currently, incremental packages support only Qwen3-ASR.

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\package-bundle.ps1 `
    -Components asr-shim -Models "asr-shim=qwen3-asr-1.7b" `
    -ModelUpdate -OutputDir dist -ZipName qwen-1.7b-update
```

On the target computer, extract to any directory and double-click "Install and Connect to Ruyi.cmd" in the package. The script reads the current user's `~/.ruyi-toolbox/components/asr-shim.json` (supports `RUYI_TOOLBOX_COMPONENTS_DIR`), automatically finds the original install directory, model directory, and Python, validates the model, copies it to a temporary directory, and after the copy is complete puts it into the original model directory, then atomically updates the model list in the registration. It does not install dependencies, does not use the internet, and does not require manual directory merging. It keeps existing models, ports, and other registration settings; to support switching between multiple models, the component switches to auto mode, with 0.6B preferred by default. Old single-model registrations are also supported, but the model folder must use the standard model directory name.

It stops if the registration is missing, or the original directory or interpreter is no longer valid; it also stops if a file in the package is corrupted or an existing model with the same name has different content, to avoid overwriting the old model. Running the same incremental package again validates the existing model and updates the registration; if updating the registration fails, the models added in this run are rolled back.

After installation, restart Ruyi Workbench and select 1.7B in the speech settings; the extracted incremental package can be deleted.

## Install on a New Machine

1. Extract this archive to any directory (do not put it in the Ruyi Workbench installation directory itself; **also do not put it in a deeply nested folder**—see "Known Limitations" below).
2. Double-click "Install and Connect to Ruyi.cmd". The first time, Windows SmartScreen may block it; click "More info → Run anyway".
3. Wait for it to finish: for each component it creates a virtual environment on the spot and installs dependencies (components for which "Package Dependency Libraries" was checked during packaging do not need the internet for this step and directly use the bundled wheel files; components without it need to download over the internet, the same as manually running `install.ps1`); components with models are registered offline directly, and components without models run their own `download-model.ps1` (download models over the internet, then register).
4. Restart Ruyi Workbench (or start it for the first time); the new components should be visible in the "MCP / Extension Components" section of the settings page.

`setup.ps1` (the script the `.cmd` calls) can also be run manually; it supports `-Only` / `-Skip` to process only / skip certain component IDs, and `-InstallUv` to install `uv` automatically when the machine does not have it:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Only asr-shim -InstallUv
```

## Why Not Package the `.venv` Directly

On Windows, a venv's `pyvenv.cfg` records the absolute path of the Python interpreter on the machine that created it; on another machine, this path usually does not exist, so the venv cannot start (let alone that a GPU build of PyTorch is tied to that machine's graphics card model). The only reliable way is to package only the **Source**, and create a venv on the new machine with the local `uv`—fortunately, `uv` installs dependencies quickly, and most components finish in tens of seconds to a few minutes (heavy ones may need to install PyTorch, which any new machine has to download on first installation anyway).

## Offline dependency libraries

"Package dependency libraries" (check it in the GUI, or CLI `-OfflineDeps`) solves the other half of the problem: the model is packaged in, but each component's own Python dependencies (those listed under `dependencies` / `[build-system] requires` in `pyproject.toml`—torch, transformers, numpy, sherpa-onnx, and the like) are by default still installed online on the target machine by `install.ps1` using `uv pip install` on the spot. When this option is checked, the packager puts the wheel files for these dependencies (including the PyTorch build selected by GPU for asr-shim) into the archive together with a copy of `uv.exe`; when `setup.ps1` sees `.offline-wheels/` in the component directory on the target machine, it sets the two environment variables `UV_OFFLINE=1` / `UV_FIND_LINKS=<that directory>` before calling `install.ps1`—the bare `uv` it calls recognizes these two variables itself, does not access the network, and only uses this local set of wheels.

**Use what is available locally first; download only what is missing.** Where these wheels come from:

- **Packages already installed in the local venv are reconstructed directly into wheel files** ([`localwheels.py`](localwheels.py), standard library only, run using the python in the component's own `.venv`)—none of the set installed and working locally needs to be downloaded again, and platform tags are preserved unchanged. The CUDA build of torch for asr-shim (nearly 3 GB) comes this way, restored within minutes and unaffected by the network. So **the component must first have been run through `install.ps1` once**.
- **Download only what is not available locally**: each requirement in `pyproject.toml` is checked one by one against the local machine, and only those not satisfied (for example, a build dependency `setuptools` not installed in the local venv) are downloaded with pip. **Wheels are selected according to the Python (3.12) specified in the component's `install.ps1`**, not according to the system Python running the packager—when the system is 3.13, direct `pip download` produces only `cp313` wheels, which a 3.12 venv cannot install.
- **The UI tells you** which one is missing: when "Package dependency libraries" is checked, it shows "N packages already present locally...; to download online: ...", and every item in the asr-shim GPU dropdown is marked "installed locally, use directly" or "download required". Selecting **NVIDIA** uses the local build; **AMD** (ROCm) and **CPU** are builds not available locally, so they are downloaded only if selected (AMD uses the official AMD direct link, ⚠ offline installation has not been verified on real hardware).
- **Self-check**: after the wheels are built, it rehearses environment setup in a brand-new temporary environment, using an **empty uv cache**, in the same way as the target machine (`UV_OFFLINE` + `UV_FIND_LINKS`); if any wheel is missing, it aborts and states this clearly. The empty cache is critical—otherwise, on this machine with many things installed, missing packages would be quietly filled in from the uv cache, and the self-check would always pass.
- Every external command has an overall timeout, its output is written to the log in real time, and if there is no activity for 30 seconds it reports "still running" once; on timeout it is killed with an explanation that the network/proxy is most likely stuck. Previously, with direct `pip download --quiet`, if the proxy hung, it would be stuck indefinitely on the "Package dependency libraries..." line, and the entire UI would be unresponsive.

This was also tested with an unreachable proxy, an empty uv cache, and only the `uv.exe` bundled in the package: running the component's `install.ps1` in the extracted directory set up the complete environment in 5 seconds, entirely offline.

If both the model and dependency libraries are packaged, the target machine only needs Python 3.12 preinstalled (the interpreter recognized by `uv venv --python 3.12`; in offline mode, `uv` does not download the interpreter itself); after Python is installed, the entire flow—extract, set up the environment, register the model, start the service—needs no network. Known limitations (AMD offline installation not verified, Python 3.12 prerequisite) are listed under "Known limitations" below.

## Progress, Cancel and Preflight

**Progress during packaging** (both UI and command line):

- UI: progress bar + "percentage · current stage · detail" (e.g. `84%  compress  model.int8.onnx  215 MB / 487 MB`) + "elapsed / estimated remaining".
  Command line: `Write-Progress` draws a progress bar, and every 5% prints one line `[ 45%] stage  elapsed 0:07, about 0:03 left`—when output is redirected to a file
  the progress bar is not visible; these lines are for that case.
- Total progress weights the stages by **estimated duration** (copy model, restore wheels, download, self-check, compress), not by bytes: stage speeds differ greatly
  (copy several hundred MB/s, restore has to compress only tens of MB/s, download through a proxy only a few MB/s), so a byte-based progress bar would sit for a long time in the download part and flash past the others.
  **Within a stage, all ratios are measured**: copy checks how many bytes the target directory has grown by; wheel restore reports `PROG written total` from `localwheels.py` every ~0.4 seconds;
  download reads pip (`--progress-bar raw`) and curl progress lines; compression uses the number of bytes written. Remaining time = elapsed time ÷
  completed ratio × remaining ratio, calibrated against measured speed (not shown when progress is below 3%, to avoid bogus reports).
- **Installing the environment on the target machine**: `setup.ps1` has an "Install extension components" overall progress bar (`[current/total]`); each component's `install.ps1` marks every step
  `[step/total steps]` and attaches a progress bar; when installing online, uv's own download progress bar is shown as usual.

**Cancel**: The UI has a "Cancel packaging" button; clicking the × in the top-right corner of the window during packaging also cancels first, cleans up, and only then closes (it does not directly abandon files that the background is still writing).
Download, restore, copy, and compression—these long loops check the cancel flag at every checkpoint; on a hit, kill the child process (together with its process tree) and delete the staging directory and the partial
`.zip.part`.

**Preflight** (blocks cases that are certain to fail before starting, and explains clearly what to do):

- **Disk space**: How much the staging directory (`%TEMP%`) and the output directory each need; if on the same drive, add them together; if insufficient, report directly "Not enough disk space: ... about X required, only Y left".
- **Network**: If downloading is needed, first use curl to probe the sites to be used (PyPI / PyTorch / AMD); if it cannot connect, report within seconds and print the current proxy—rather than, as
  before, letting pip use a hung proxy and stall silently for more than ten minutes. If a graphics card type of "installed locally" is selected, no network access is needed.
- Whether the output directory is writable, and whether the archive name contains illegal characters.

**Hang detection and verification**: If pip has no output for 240 seconds or curl for 180 seconds, treat it as hung, kill it, and report an error; external commands have a separate overall time limit; after 30 seconds with no activity, print a line
"still running". The zip is **first written as `.zip.part`** (directly in the output directory, no longer first to `%TEMP%` and then moved across drives); after writing, verify the zip's **file count and
total byte count** match the staging directory; only after passing is it renamed to `.zip`—so an intermediate failure or cancellation will not leave a plausible-looking incomplete package, and will not overwrite the old package.
Failure messages are turned into plain language (disk full, path too long, file in use...), and no longer always say "most likely the path is too long".

## Tests

```powershell
python -m unittest discover -s tools/tests
```

Contains two parts: unit tests for `localwheels.py` (version comparison, wheel tags, restored content and RECORD hashes, byte progress), plus checks for all `.ps1`
files (syntax, UTF-8 BOM + CRLF, no stray carriage returns) and `progress_tests.ps1` (progress model, external command timeout / hang / cancel, copy, compression
and verification, Preflight). Does not use the network and does not touch real models.

## Specification for new components

`package-bundle.ps1` discovers components automatically by convention (one level under the root directory, or one level under `mcp/`, with `pyproject.toml` +
`scripts\install.ps1` is enough), with no need to change this script. For the complete list—including "can package automatically without changing the script, but for more precise model
parameters you still need to change one small table"—see [`../docs/00-component-registry.md` §6](../docs/00-component-registry_EN.md#6-packaging-and-migration-toolspackage-bundleps1-from-2026-09-21).

## Known limitations

- **Path too long**: Windows PowerShell 5.1 (this script runs on it) is unfriendly to full paths longer than 260 characters. Model files number in the hundreds and file names are long to begin with; when packaging/extracting, if the directory you put them in is itself deep (especially the OneDrive-synced `Documents` directory like `C:\Users\<name>\OneDrive - <company name>\Documents\...`), you occasionally hit this limit. The packaging step already avoids long paths (assembly and compression both happen at a short path under the system temp directory, and only the final `.zip` file is moved to your output directory), but the **Extract** step is not controlled by this script (it is Windows' own extraction logic); if you hit it, extract to a shallower directory (for example directly under the `C:\` root), or search system settings for "Enable Win32 long paths" and turn it on.
- **`uv` is a hard dependency**: If the target machine does not have it, `setup.ps1` will tell you how to install it, or add `-InstallUv` to install it automatically (this requires network access to pull the install script from astral.sh; components bundled with the offline dependency store also package a copy of `uv.exe`, see "Offline dependency store" above; in that case the target machine does not need to install uv itself first, and `-InstallUv` is not needed either).
- **AMD ROCm offline packaging is not verified on real hardware**: asr-shim's `install.ps1` installs ROCm PyTorch using several hardcoded direct wheel links rather than a PyPI-compatible index, which `uv`'s `--offline`/`--find-links` cannot manage. The packager downloads these files with `curl` to `.offline-wheels\rocm\`; the AMD branch of `install.ps1` installs the local files directly when it sees this directory; the offline self-check also dry-runs it. But this path **has not been offline-installed on a real AMD card**. Inference on ROCm itself has been run successfully on real hardware on an RX 7650 GRE (using exactly the versions corresponding to these files, see asr-shim README "AMD real-hardware test"); the only unverified part is the step "package → offline install on an AMD target machine".
- **A single file over 2 GB is no longer a problem**: Previously compression used `Compress-Archive`, which in Windows PowerShell 5.1 reports `Stream was too long` when a single file exceeds 2 GB (tested: a 2.3 GB file always fails), while Qwen3-ASR-1.7B's `model.safetensors` is 4 GB and the CUDA PyTorch wheels are nearly 3 GB. Now it writes directly with .NET's `ZipArchive` streaming; already-compressed items such as wheels and weights use "store only", so no time is wasted compressing them again.
- **The offline dependency store does not contain the Python interpreter itself**: The target machine must have Python 3.12 preinstalled (`uv venv --python 3.12` looks for it), and in offline mode `uv` will not go online to download the interpreter.
