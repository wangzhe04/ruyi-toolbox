# 00 · Component registration convention (ruyi-toolbox ⇄ Ruyi Workbench)

[中文](00-component-registry.md) · **English**

> On 2026-09-21, the user decided: “Everything under ruyi-toolbox works this way — if it is MCP, configure it automatically; other tools are also automatically detected and connected.” The goal is out-of-the-box use.
> This document is the **only** integration surface between the two repositories: toolbox components only register themselves according to this document; Ruyi only reads registrations and does not read any component's code directory.

Components can choose to support [Ruyi HyperLink v1](10-ruyi-hyperlink_EN.md) in addition to their existing interface. The registration format, old clients, and service lifecycle are unchanged.

## 1. In one sentence

After a component is installed, place a registration file under `~/.ruyi-toolbox/components/`; when Ruyi starts, it scans this directory,
**if it is a service, start it and connect it as an endpoint for the corresponding capability; if it is MCP, add it to the MCP server list**. Uninstall = delete that registration file.

## 2. Registration file

- Location: `~/.ruyi-toolbox/components/<id>.json` (Windows: `%USERPROFILE%\.ruyi-toolbox\components\<id>.json`).
- Encoding: UTF-8 **without BOM**, LF. How to write: first write a temporary file in the same directory, then rename (atomic). This is the **only** place a component may write outside its own installation directory.
- `<id>`: `[a-z0-9][a-z0-9-]{0,39}`, consistent with the file name and unique across the whole toolbox.
- **The registration file exists = Ruyi will execute it**. Therefore, before registration, the component must run a self-check (the executable exists, dependencies are installed, required models/data are present),
  and if the self-check fails, do not register and state the reason clearly. Do not register something that cannot start.
- For any `schema` it does not understand, `kind` it does not understand, or file that fails validation, Ruyi treats it as "not installed", logs one entry, and does not report an error or interrupt startup.

### 2.1 Common fields

```json
{
  "schema": 1,
  "id": "asr-shim",
  "kind": "service",
  "name": "Local Speech Recognition (Qwen3-ASR)",
  "version": "0.1.0",
  "run": {
    "command": "C:\\path\\to\\ruyi-toolbox\\asr-shim\\.venv\\Scripts\\python.exe",
    "args": ["-m", "ruyi_asr_shim"],
    "cwd": "C:\\path\\to\\ruyi-toolbox\\asr-shim",
    "env": { "RUYI_ASR_MODEL_DIR": "C:\\path\\to\\ruyi-toolbox\\asr-shim\\models\\Qwen3-ASR-0.6B" }
  },
  "registeredAt": "2026-09-21T00:00:00.000Z"
}
```

- `run.command`/`run.cwd`: **absolute paths**, and they must exist. Ruyi does not execute through a shell (`spawn(command, args, { shell: false })`),
  does not perform any string concatenation, and does not expand environment variables. `args` is an array of strings (≤ 32 items, each ≤ 1000 characters); `env` is a string-to-string map (≤ 32 items).
- Every component states four things: `storesText`, `sendsOut`, `needs` and `licences`. §2.5 explains them and says what a missing one counts as.
  Some descriptive fields are optional: `hardware`, `sizeMiB`, `managedBy` (written by the component manager, explained in [document 14](14-component-packages.md), Chinese).
  Older Ruyi versions ignore all of these. The whole file must still not exceed 32 KB.
- `name`: human-readable name (≤ 80 characters), shown on Ruyi's settings page and in the "New component discovered" prompt.
- All configurable options must be supplied through `args`/`env` — Ruyi will not append arguments to the end of the command line.

### 2.2 `kind: "service"` — a small resident HTTP service on the local machine

```json
{
  "kind": "service",
  "service": {
    "port": 8790,
    "portEnv": "RUYI_ASR_PORT",
    "health": "/health",
    "component": "ruyi-asr-shim"
  },
  "provides": [
    { "type": "asr", "basePath": "/v1", "model": "qwen3-asr-0.6b", "protocol": "transcriptions" }
  ]
}
```

`service.port` is the preferred port, an integer from **1024 to 65535**. Ruyi checks this range when it reads the registration; anything else counts as "not installed".

Two optional fields (2026-09-21, wave 133; older Ruyi versions that do not recognize them ignore them):

- `service.unload`: a POST path (such as `/v1/unload`). When the user **switches speech recognition away** in Ruyi (changes model, changes provider, turns it off), Ruyi immediately calls it. The component should unload the loaded models in place, release VRAM, and return `{"ok": true, "unloaded": <bool>}`. Without this field, rely only on the component's own idle unload.
- `provides[].models`: `[{ "id", "label" }, …]`, multiple optional models on the same endpoint (such as asr-shim's `qwen3-asr-auto` / `qwen3-asr-0.6b` / `qwen3-asr-1.7b`). If provided, populate the list from it (`label` is the text shown in that field on the settings page, for example "1.7B (more accurate, about 5 GB VRAM)"); `model` remains the default one and must be in the list. Whichever `model` the transcription request carries, the component uses that one (switch loads if it changes).

How Ruyi treats it:

1. First probe `http://127.0.0.1:<port><health>`: if it is already alive and `component` in the response body JSON equals the registered `service.component` → use it directly (started manually by the user), **do not launch a second one**.
2. Not alive → launch it. Port occupied (what is probed is not this component) → Ruyi picks another free port and tells the component through the environment variable named by `portEnv`. **The component must treat the port in the environment variable as authoritative**; the registered `port` is only the preferred one.
3. Also pass `RUYI_TOOLBOX_PARENT_PID=<Ruyi's pid>`.
4. Health polling ≤ 20 seconds; if it does not start, give up, log it, and truthfully show "did not start" and the last few lines of stderr on the settings page; do not retry forever.
5. When Ruyi exits, kill the child processes it launched (the entire process tree). Do not kill those it did not launch (the case in item 1).
6. Wire capabilities according to `provides`. Currently recognized `type` values:
   - `asr`: speech recognition endpoint. Ruyi generates a provider entry (address `http://127.0.0.1:<actual port><basePath>`, no key, model `model` with the speech recognition marker, `protocol` set to `transcriptions` or `chat-audio`). **When the user has not yet configured speech recognition, automatically select it; if something else is already configured, only list it as a candidate and never change the user's choice**; if the user later manually turns it off or switches away, Ruyi will not automatically select it again.
   - `asr-stream` (2026-09-21, wave 130): **streaming** speech recognition endpoint, for the input box microphone "text as you speak". Ruyi generates a provider entry (address `http://127.0.0.1:<actual port><basePath>`, no key, model with the `asr-stream` marker), with the same auto-selection rules as `asr` (`asrStreamProviderId`/`asrStreamModel`). The interface is "HTTP with sessions", not WebSocket; see `docs/02-asr-stream-plan.md` §2: `POST {basePath}/stream/sessions` → `{id}`; `POST …/sessions/{id}/audio` (16 kHz PCM16LE, single chunk ≤ 1 MB) → `{partial, finals:[{text,startMs,endMs}]}`; `POST …/finish`; `DELETE …/{id}`. The `protocol` field is not used.
   - **One component can provide multiple at the same time** (2026-09-21, 131c): after an `asr-stream` component is configured with SenseVoice, `provides` contains both `asr-stream` and `asr`; Ruyi generates **one** provider entry and two models with different markers; each of the two pairs of config keys is auto-selected by the above rules.
   - `tts`, `embedding`, `ocr`, etc. will be added later; Ruyi skips unknown `type` directly (forward compatibility), so a component can register first and Ruyi support it later.

Behaviors that service components must follow:

- **Bind only `127.0.0.1`**; no authentication is premised on local-only reachability, so reject requests whose `Host` is not `127.0.0.1:<port>`/`localhost:<port>` (to prevent DNS rebinding) and requests with an `Origin` header (to prevent web pages from cross-site calls to local ports).
- `health` returns 200 JSON containing at least `{"ok": true, "component": "<same as registered>", "version": "…"}`; liveness probes must not trigger heavy work (loading models, etc.).
- **Parent process watchdog**: if `RUYI_TOOLBOX_PARENT_PID` is given, check every ≤ 5 seconds whether that pid is still alive; if it is not, exit cleanly by itself. When Ruyi is force-killed or crashes, item 5 cannot run in time; rely on this rule to leave no orphans (especially not orphans holding VRAM). On Windows, use a reliable method to determine pid liveness (`OpenProcess` + `WaitForSingleObject`/`GetExitCodeProcess`, or psutil); do not parse `tasklist` output.
- **Idling must be light**: Ruyi launches it as soon as Ruyi starts, and most of the time it is idle. Heavy dependencies (torch, etc.) must wait for the first real request before importing or loading.
- Startup failures such as an occupied port must **exit immediately with a non-zero status** and leave one plain-language sentence on stderr; do not hang retrying.
- Do not open windows or read stdin; logs go to stderr and record only metadata (Ruyi connects it into its own logs, so it must not contain user content).

### 2.3 `kind: "mcp"` — Standard stdio MCP server

```json
{
  "kind": "mcp",
  "mcp": { "transport": "stdio" }
}
```

`run` is the startup command for the MCP server. Ruyi connects it as an external MCP server (internal id `toolbox-<id>`, display name from `name`); the lifecycle, tool list, and permission levels all use Ruyi's existing MCP mechanism — a component does not need to, and should not, know how Ruyi manages MCP internally. Only `stdio` is supported. Anything a tool provides for the model must be MCP; do not invent a third connection method.

Optional field `hyperlink` (workbench 3.1 and later; older versions ignore it): declares which tool submits, queries and stops, and where the results lie. With it, the workbench waits for the user, finds jobs again after a disconnection and puts results into the project history.
The guide in the workbench repository, [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md), is the single source for its fields and rules. They are not repeated here.

### 2.4 On-demand motion components

Accept only the combination `id=motion-reference`, `kind=worker`, and `protocol=ruyi.motion.v1`. Older workbenches ignore this type. Continue to use the schema, run, self-check, and registration rules in §2.1. Ordinary command-line scripts do not need to be registered.

- The workbench starts the registered command only when the component is enabled, command tools are allowed, and the native tool permission check passes. There is no HTTP port, and it does not register a model provider or MCP tools.
- Run one task at a time. Standard input is one line of UTF-8 JSON; the only field, `directory`, is a private absolute directory created by the workbench. The directory contains request.json and one of input.mp4, input.webm, input.npz, or input.json. The command line carries no user-supplied arguments.
- Standard output returns only `{"ok":true}` or a short error such as `{"error":"person_not_tracked"}`. Success ends with exit code 0. The workbench takes only animation.blend, review.mp4, report.json, and motion.json, rechecks permissions, and writes them to a new directory. On failure or cancellation, clean up the staging directory.
- See the instructions installed with the component for detailed parameters.

### 2.5 Four things every component states (read by Ruyi 3.2.0 and later)

They are the same for all three kinds and stand at the top level of the registration file, not inside `hyperlink`:

```json
{
  "storesText": false,
  "sendsOut": false,
  "needs": { "workbench": "3.0.0", "contract": [1, 1] },
  "licences": [
    { "part": "code", "name": "asr-shim", "licence": "Apache-2.0" },
    { "part": "weights", "name": "Qwen3-ASR 0.6B", "licence": "Apache-2.0" }
  ]
}
```

| Field | What it says | If it is missing or wrong |
|---|---|---|
| `storesText` | Whether words of the user are kept on the disk of this computer. Lines to be spoken, recognized speech and prompts count, and so do logs and caches | Counts as yes |
| `sendsOut` | Whether anything it is given can leave this computer. Passing it to another service, uploading it, or putting it into an error report that goes online all count. Downloading a model without sending anything of the user does not count. Handing the result back to Ruyi does not count either; from there on Ruyi is responsible | Counts as possible |
| `needs` | `workbench`: the oldest Ruyi version. `contract`: the usable versions of the connection contract, `[oldest, newest]` | Counts as working with all |
| `licences` | One row for each part. `part` is `code` (the component's own program), `library`, `embedded` (a library inside another file) or `weights` (the model), plus `name` (≤ 80 characters) and `licence` (≤ 160 characters). A model gets a row of its own, never inside the row of the program | The settings page says that no licence is stated |

- `storesText` and `sendsOut` accept only `true` and `false`. Writing `"no"` is the same as writing nothing.
- The settings page names a field that is wrong. The component goes on working.
- A component that states `sendsOut: false` but has a tool with `network: true` in `hyperlink.tools` counts as one that may send.
- These are promises to the user. Ruyi cannot see what the program does inside, so the settings page writes "It states that …". Check both fields again whenever the code changes.
- If `needs` does not fit, Ruyi does not start the component and says which of the two to update first. After the update nothing else has to be done, and the choices of the user are still there.
  Only the three numbers of a version count, so `3.2.0-preview.1` counts as `3.2.0`.
- Components that register themselves with `register`, without the component manager, state these four as well.

**Speech recognition while privacy protection is on.** Private parts of a text can be replaced by codes, a recording cannot be rewritten like that. So a recording only goes to a component from which nothing leaves this computer. A component that provides `asr` or `asr-stream` has to meet all of these:

1. The registration says `"sendsOut": false`.
2. `/health` answers with exactly the `component` and `version` of the registration, and both state a version.
3. `/health` answers fast at all times, also while it recognizes. Ruyi asks before every piece of sound, and without an answer it sends nothing.
4. The connection stays open after `/health` (HTTP/1.1, no `Connection: close`). The sound follows on the same connection.
5. No redirects. Ruyi does not follow them.

If one of these is missing, the component gets no recording, and the user reads why.

asr-shim 0.2.1 and asr-stream 0.2.0 were published before this rule. Ruyi knows these two versions by the digests of their program files if the component manager installed them; those need no update. Copies installed by script or from the portable package are not recognised: install the same version once with the component manager, or update the code and register again. The portable package of asr-shim brings Python 3.11 and cannot be taken over by the component manager: get the current portable package and run its `Register.cmd` again. **Every later version of the two has to state `sendsOut` itself. Otherwise voice input under privacy protection stops working with that update.**

## 3. Security boundaries (both sides must follow)

- The registration directory is under the user's home directory, in the same trust domain as Ruyi's own `config.json`: anyone who can write here can already change Ruyi's configuration. Ruyi provides no way to write registration files or change the commands in them through the HTTP API — **commands come only from files on disk** (the exact wording in §4 of main repo document 26).
- Ruyi writes an audit log every time it launches or connects a component (component id, command, pid, result); the first time it sees a component, it shows the user a visible notice: "Discovered and connected <name>". The settings page can disable them one by one or turn off auto-discovery entirely. **Automatic, but not silent.**
- Disabling is a switch on the Ruyi side and does not delete the registration file; only uninstalling deletes it.

## 4. Checklist for component authors

1. The component provides two actions, `register` and `unregister` (subcommands or scripts); the install script calls `register` at the end.
2. `register` runs a self-check first, then writes atomically; `unregister` deletes the file (if the file is absent, that also counts as success).
3. Follow the behavior rules in §2.2/§2.3. 4. The README must state clearly: registration happens after installation, Ruyi connects automatically, how to disable, and how to uninstall.
5. Do not put any keys in the registration file.
6. State the four things of §2.5 in the registration. Read the code before you write `storesText` and `sendsOut`; logs and caches count too.
7. To have your component discovered automatically and packaged correctly by `tools/package-bundle.ps1` (so no installation steps need to be typed by hand on another machine), follow the checklist in §6.

## 5. How edge cases are handled (added after integration testing on 2026-09-21)

- **File name does not match `id`**: Ruyi treats the component as not installed (it does not guess which is correct). The component's `register` must ensure the two match.
- **Registration remains but the contents are gone** (the entire directory was moved/renamed, or the virtual environment was deleted): `run.command`/`run.cwd` does not exist → Ruyi treats the component as not installed and writes one log entry; it does not crash and does not execute anything else. The fix is to rerun the component's `register` in the new location.
- **Automatically generated providers appear in Ruyi's provider list**: a component that provides only `asr` has no chat interface; if selected for chat, it gets a 404. This is a to-do on the Ruyi side (keep speech-only entries out of the chat model candidates); components do not need to do anything about it.
- **On Windows, venv's `python.exe` is a forwarding shim**: there will be two python processes in the process table. Ruyi kills the whole tree when reclaiming; the component's own parent-process watchdog is a second safeguard.

## 6. Packaging and migration (`tools/package-bundle.ps1`, from 2026-09-21)

To move installed components to another machine without typing each `install.ps1`/`download-model.ps1` by hand, the root [`tools/package-bundle.ps1`](../tools/package-bundle.ps1) can package **selected components** (optionally with already downloaded models; optionally with the Python dependency wheels needed to set up the environment — with both included, the entire setup process on the target machine can run completely offline) into a zip archive; on the new machine, extract it and double-click "Install and Connect to Ruyi.cmd" inside. This creates a virtual environment and installs dependencies for each component, then: if models are included, register offline directly; if not, run the component's own `download-model.ps1` (downloads over the network). See [`tools/README.md`](../tools/README_EN.md) for usage; this section is **for component authors** — what your component must meet for this tool to discover and package it correctly.

### 6.1 Minimum requirements for auto-discovery (if not met, the component will not appear in the candidate list)

1. The component directory is one level below the repository root, or one level below `mcp/` (`mcp/<name>/`) — consistent with §1's "one component per top-level directory";
   the packager only recognizes one additional level of nesting.
2. The directory contains both `pyproject.toml` and `scripts\install.ps1` (path and case must be correct).
3. `install.ps1` is **idempotent** and **uses only paths relative to itself** (`$here = Split-Path -Parent $MyInvocation.MyCommand.Path`,
   `$root = Split-Path -Parent $here`, the venv is created at `$root\.venv`) — the `install.ps1` of the two components in this repository already has this shape;
   copy it as is. The `setup.ps1` generated by the packager invokes it at **any extraction location**; the paths `install.ps1` calculates itself must follow the extraction location,
   and must not hardcode packaging-time paths.
4. The component's Python package directory name has the form `ruyi_<name>/` and contains `__main__.py` — the packager uses this pattern to infer the module name
   (for `python -m <module> register`). The two existing components (`ruyi_asr_shim` / `ruyi_asr_stream`) are both like this.

### 6.2 `pyproject.toml` must explicitly list packages (not optional)

```toml
[tool.setuptools]
packages = ["ruyi_your_component_name"]
```

**Without this line, packaging downloaded models will fail outright**: the model directory (`models/`) is placed into the component folder by the packager as a sibling of the source, `uv pip install -e .` triggers setuptools automatic package discovery, which also treats `models/` as a "top-level package" candidate and reports `Multiple top-level packages discovered in a flat-layout`; `install.ps1` fails outright. The two existing components are already written this way; copy it for new components, and do not rely on "I won't package models anyway"—you do not know who might want to package them later.

### 6.3 Model directory conventions (only needed if you want "optional packaging of downloaded models")

- The model location is always called `models/`, directly under the component root (a sibling of `ruyi_<name>/`).
- Each optional model (different sizes, different variants) has its own subdirectory; the directory name is its identifier (for example `Qwen3-ASR-0.6B-hf`, `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17`) — the packager lists candidates by subdirectory name and does not inspect directory contents.
- Having no `models/` directory is also completely fine: the packager classifies the component as "has no model concept", packages only source, and the target machine runs `register` directly (with no arguments). Most MCP-type components are likely to be this type.

### 6.4 To get "package downloaded models → offline registration on the target machine", do one more thing

The packager will not guess which arguments your `register` should receive (`--model-dir`? `--models-root`? Both?) — this is registered in the `$script:ComponentOverrides` table at the top of `tools/package-bundle.ps1`. Even if your component id is not in the table, packaging still works (it takes a generic fallback: one model selects `--model-dir`, multiple models select `--models-root`; this may work but is not necessarily correct). **To have the packager assemble exactly the arguments your component recognizes**, add an entry to that table:

```powershell
"your-component-id" = @{
    Name      = "Human-readable name"
    ModelKind = "sizes"   # or "pair" (two independent slots, streaming + offline, see the asr-stream entry)
    SizeChoices = @(
        @{ Key = "name used with --model"; Dirname = "subdirectory name under models"; Label = "description shown in the GUI" }
    )
    BuildRegisterArgs = {
        param($Selection)   # which ones were selected this time
        if (-not $Selection -or $Selection.Count -eq 0) { return $null }   # nothing selected = no model passed
        @("register", "--parameter-name-your-component-accepts", (Join-Path "{CompDir}" "models"))   # don't change {CompDir} — the real path is computed on the target machine
    }
}
```

`{CompDir}` is the only placeholder; `setup.ps1` replaces it on the target machine with the real absolute path of this component after extraction — do not hardcode any path anywhere else (packaging-time paths have no meaning on the target machine).

### 6.5 Things the packager does not handle and the component already handles itself

- The packager **only copies source + the model subdirectories you selected** and does not touch build artifacts such as `.venv*` (any suffix), `__pycache__`, `*.egg-info`, `.pytest_cache` — the virtual environment on the target machine is always created on the spot by `setup.ps1` (a venv is not portable across machines; see the note in `tools/README.md`), so you do not need to worry about them being packaged by mistake.
- `tests/` and `samples/` are not packaged by default (for development; they do not affect component operation); if you really want to include them, check "Include test code" in the packager UI.

### 6.6 To “package dependency libraries → install the environment on the target machine without network access”, getting `pyproject.toml` right is enough (most components do not need script changes)

**Mechanism: prefer what is already on the local machine; download only what is missing.** The packager does not go online to resolve dependencies again. Instead:

1. Run [`tools/localwheels.py`](../tools/localwheels.py) with **your component's own `.venv` python** to **restore the locally installed packages (the `importlib.metadata` RECORD) to wheel files**—nothing in the set already installed and working on the local machine needs to be downloaded again, and the wheel platform tags (`cp312-…-win_amd64`) are kept as-is. So the component must first have run `install.ps1` once (so `.venv` exists).
2. Use `[project] dependencies` and `[build-system] requires` in `pyproject.toml` (`Get-PyProjectDeps` extracts them with a regex; the ordinary form of “one quoted string per item” is enough) and ask item by item: does the local machine satisfy it? **Download only those that are not satisfied** (typical example: the build dependency `setuptools`, which is not in the local venv). Ticking “Package dependency libraries” in the GUI shows “N packages already on the local machine…; need to download from the network: …”; command-line mode writes this to the log.
3. Downloads use the system pip, but **wheels are selected according to the Python version written in the component's `install.ps1`** (`--python-version 3.12 --platform win_amd64 --only-binary=:all:`), **not** according to the system Python running the packager—otherwise, if the system is 3.13, all downloaded wheels are `cp313` wheels, and the 3.12 venv cannot install them offline.
4. **Offline self-check**: in a brand-new temporary Python environment, with an **empty uv cache**, follow the target machine's `setup.ps1` method (`UV_OFFLINE=1` + `UV_FIND_LINKS`) to first dry-run dependency resolution and then actually install the project itself once. The empty cache is critical—otherwise, on a machine where a lot has been installed, missing packages are quietly supplied from the uv cache, and the self-check always passes. If it fails, abort packaging and state clearly what is missing.

**Exception: packages that choose their own build by GPU when dependencies are installed** (for example, asr-shim's `install.ps1` selects the CPU/CUDA/ROCm build of PyTorch by GPU; such packages are not explicitly written in `dependencies`)—add the two entries `GpuOrder`/`GpuTorch` to your component's entry in `$script:ComponentOverrides` so the packager knows which builds are available:

```powershell
GpuOrder = @("nvidia", "amd", "cpu")     # Order in the UI dropdown (Hashtable itself doesn't preserve order)
GpuTorch = @{
    nvidia = @{ Label = "Description displayed in the GUI dropdown"; IndexUrl = "https://download.pytorch.org/whl/cu128"; Approx = "~3 GB" }
    cpu    = @{ Label = "……"; IndexUrl = "https://download.pytorch.org/whl/cpu"; Approx = "~200 MB" }
    amd    = @{ Label = "……"; Rocm = $true; Approx = "several GB" }   # Direct link type: no index, see below
}
```

- **Select the build installed in the local venv (look at `+cu128`/`+cpu`/`+rocm` in the torch version number) and nothing needs to be downloaded**; only selecting another build downloads—the `IndexUrl` type uses the PyTorch index and downloads only torch itself (its dependencies are already on the local machine).
- **`Rocm = $true` (direct-link type)**: AMD's ROCm consists of several hard-coded direct links, not a PyPI-compatible index, so `uv`'s `--offline`/`--find-links` cannot handle them. The packager downloads them with `curl` to `.offline-wheels\rocm\`; when the AMD branch of `install.ps1` sees this directory, it installs the local files directly. The version numbers must match those in `install.ps1`—put them in the `Rocm` table of `$script:ComponentOverrides`; packaging checks them and reports an error on a mismatch.
- The `gpuVariant` written into the manifest makes `setup.ps1` pass `-Gpu <variant>` to `install.ps1`: install whichever PyTorch build the package carries, and do not let `install.ps1` guess again from the **target machine's** GPU (with an NVIDIA build in the package and an AMD card on the target machine, it goes online to download ROCm, which necessarily fails offline).

For components without a `GpuTorch` table, “Package dependency libraries” in the GUI is just a switch. If there is one (currently only asr-shim), there is an additional GPU type drop-down, with each item labeled “already installed locally, use directly” or “download required”; `-OfflineDeps` is given `nvidia`/`amd`/`cpu`, not just any non-empty value (any other value reports an error and no longer quietly skips PyTorch).

> **⚠ The AMD offline packaging path has not been verified on real hardware** (inference on ROCm itself has been run successfully on real hardware on an RX 7650 GRE; see the asr-shim README; but packaging ROCm dependencies and installing offline on an AMD target machine has not been done): the download, directory convention, and the local-file branch of `install.ps1` have all been checked against the AMD official documentation and the existing online branch's implementation, and the offline self-check also dry-runs it, but it has not been installed or run on a real AMD card.
