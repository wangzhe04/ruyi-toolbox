# Read-only review of ruyi-toolbox

**I found four must-fix defects and six should-fix defects. No files were changed.**

The most serious findings concern deletion outside the installation directory, incomplete recordings presented as successful transcriptions, and private OCR text left behind after a deletion request.

I verified the findings through source inspection and small, isolated Python and PowerShell reproductions. All filesystem operations that would modify anything, network requests, model operations and Windows deletion calls were replaced with in-memory substitutes.

## Must fix

### 1. The manager can delete personal files through a Windows directory junction

**Where**

- `manager/ruyi_manager/engine.py:35–71` — `Engine.recover`, `_empty_staging`
- `manager/ruyi_manager/engine.py:382–405` — `Engine._remove`
- `manager/ruyi_manager/fsops.py:304–360` — `recycle_problem`, `to_recycle_bin`
- `manager/ruyi_manager/__main__.py:183–188,280–298` — `menu`, `menu_uninstall`

**Steps**

A user with limited disk space redirects the manager's temporary directory `t` to an existing folder on another drive using a Windows junction. Alternatively, they redirect `work\audio-notes` to an existing documents folder.

They open the manager or uninstall the component with the option to recycle its work.

**What happens**

Startup cleanup enumerates everything inside `t`, including unrelated files in the junction destination. It attempts to remove every entry.

The uninstall path resolves the work-folder junction to its actual destination and passes that destination to Windows for deletion.

**Proof**

I ran `_empty_staging` with a simulated directory containing `family-photos` and `backup.zip`. It requested removal of both.

I separately ran `to_recycle_bin` with a simulated junction and captured the Windows Shell operation without executing it.

| Input | Captured deletion target |
|---|---|
| `C:\Toolbox\work\audio-notes` | `D:\Documents` |

The existing link protection in `fsops.remove_tree` at lines 290–301 does not protect either path. The staging function enumerates children first, and the recycle function explicitly resolves the junction.

**Small repair**

Reject reparse points in the manager-controlled staging and work paths before traversing or deleting them. Restrict staging cleanup to directories the manager actually created. Never pass a resolved external destination to the recycle operation.

Actual Windows deletion was deliberately not exercised.

### 2. Both speech services accept half a recording as a complete recording

**Where**

- `asr-shim/ruyi_asr_shim/audio.py:119–143` — `_decode_wav_stdlib`
- `asr-stream/ruyi_asr_stream/audio.py:39–74` — `decode_wav_to_mono16k`
- `asr-shim/ruyi_asr_shim/server.py:489–505` — `ShimHandler._transcribe`
- `asr-stream/ruyi_asr_stream/server.py:336–346` — `StreamHandler._transcriptions`

**Steps**

A WAV recording is copied incompletely, or its recording application crashes after writing the header. The remaining file contains valid PCM data ending on a complete sample boundary. The user submits it for transcription.

**What happens**

Both decoders accept the available samples. The services proceed with recognition without warning that the recording is incomplete.

**Proof**

I generated a two-second, mono, 16 kHz PCM WAV entirely in memory. I removed the final second while retaining the original header.

| Measurement | Result |
|---|---:|
| Frames declared in header | 32,000 |
| Frames actually available | 16,000 |
| Duration accepted by asr-shim | 1.0 seconds |
| Duration accepted by asr-stream | 1.0 seconds |

Both functions completed normally. The reproduction used Python's real WAV reader and a lightweight substitute for NumPy's sample container.

`wave.readframes()` permits short reads. Neither decoder compares the resulting byte count against the declared frame count.

**Small repair**

Check the size of the returned PCM data against `nframes * nchannels * sampwidth`. Report an incomplete recording when fewer bytes arrive. In the shim, ensure this error survives the generic fallback to `soundfile`.

### 3. Scan-text can leave private text behind while reporting success

**Where**

- `scan-text/ruyi_scan_text/server.py:345–355` — `Service._clear`
- `scan-text/ruyi_scan_text/server.py:357–390` — `Service.read`
- `scan-text/ruyi_scan_text/jobs.py:234–249,329–340,379–386` — `Studio.finish`, `vanish`, `forget`
- `scan-text/README.md:54,78–80` — documented deletion behavior

**Steps**

Submit several documents. One finishes and another fails after some pages have been recognized. A backup or synchronization program holds the partial text file open. Ask Ruyi to cancel the job and remove its unfinished text.

A second route is to submit a temporary recognition and retrieve its final piece while its files are locked.

**What happens**

For the mixed batch, the overall job is `done`. `_clear` handles that state before checking whether deletion returned `"stays"`.

For a temporary recognition, `read` calls `vanish` and discards its return value entirely.

**Proof**

I exercised both functions with failed deletion results.

- `_clear` received `"stays"` and returned `ok: true`, `state: done`, with a message saying there was nothing requiring cancellation.
- `read` received `False` from `vanish` and returned `ok: true` with the text and no deletion warning.

The temporary-job code does attempt later cleanup. The caller receives no indication that the promised immediate deletion failed.

**Small repair**

Handle `"stays"` before the `done` branch. Return `scan.text_kept` or an explicit deletion-pending field when `vanish` fails. Preserve successfully completed documents while retrying partial-text deletion.

### 4. The manager approves an unavailable speech capability

**Where**

- `asr-stream/package.json:175–204` — registered capabilities
- `asr-stream/ruyi_asr_stream/server.py:483–489` — `serve`
- `asr-stream/ruyi_asr_stream/server.py:292–317` — `_health`, `_transcriptions`
- `asr-stream/ruyi_asr_stream/server.py:572–588` — `doctor`
- `manager/ruyi_manager/doctor.py:187–212` — `start_service`

**Steps**

Install asr-stream with both Zipformer and SenseVoice. The streaming model loads, but SenseVoice fails during initialization, for example because available memory is insufficient.

Run the manager's health check.

**What happens**

The service intentionally continues with streaming enabled. Its registration still advertises whole-sentence recognition. The manager approves startup even though that endpoint cannot operate.

**Proof**

The component's own doctor checks that the offline model files exist. It does not instantiate the offline recognizer.

I exercised the real health-response and transcription-handler functions with an unavailable offline backend, then passed that health response through the manager's startup checker using simulated HTTP transport.

| Check | Result |
|---|---|
| Service health | `ok: true`, `loaded: true`, `offline: null` |
| Whole-sentence transcription | HTTP 409, `offline_not_configured` |
| Manager startup check | `passed`, `ok` |

The manager checks the component identifier and version but ignores the advertised capabilities.

**Small repair**

When the record advertises both `asr-stream` and `asr`, require the health response to confirm the offline model. Report degraded operation and either remove the unavailable capability from registration or reject that installation until repaired.

The reproduction proves the disagreement between the two programs. I did not load a real SenseVoice model.

## Should fix

### 5. A supported bundle selection produces an installation that cannot register

**Where**

- `tools/package-bundle.ps1:103–116` — asr-stream `BuildRegisterArgs`
- `tools/package-bundle.ps1:951–976` — `Get-BundleWorkPlan`
- `tools/package-bundle.ps1:1565–1584` — generated setup script
- `tools/package-bundle.ps1:1711–1742,1950–1953` — `Show-PackagerGui`
- `asr-stream/ruyi_asr_stream/registry.py:62–90` — `self_check`

**Steps**

In the packaging GUI, choose to download the streaming model on the destination machine. Include the already-downloaded SenseVoice model.

**What happens**

The package contains SenseVoice only. Setup chooses direct registration because registration arguments are present, so it never runs the download script for the missing streaming model.

**Proof**

The PowerShell argument-building logic produced:

```text
register --offline-model-dir {CompDir}\models\SenseVoice
```

I exercised the registry self-check with a valid simulated offline model and no streaming directory. It rejected the request for precisely that missing directory.

The reverse selection also skips downloading the omitted offline model, despite the GUI promising a download.

**Small repair**

Either disallow an offline-only selection in the packaging GUI and command-line planner, or record and download each missing model separately before registration. Make the optional-model label accurately describe what setup will do.

### 6. Custom toolbox locations split registration between different folders

**Where**

- `manager/ruyi_manager/home.py:32–34` — `default_records`
- `asr-shim/ruyi_asr_shim/registry.py:47–56` — `components_dir`
- `asr-stream/ruyi_asr_stream/registry.py:44–53` — `components_dir`
- `tools/package-bundle.ps1:1420–1432` — `Get-ModelUpdateSetupText`
- `tools/plan_component_move.py:175` — default registration location

**Steps**

Set `RUYI_TOOLBOX_HOME` to a directory on another drive. Install a speech component using its own scripts, then open the component manager or apply a model-update bundle.

**What happens**

The manager and the manual installers look in different locations.

**Proof**

With a simulated Chinese Windows username and `RUYI_TOOLBOX_HOME=D:\RuyiData`, the actual path-selection functions returned:

| Program | Registration directory |
|---|---|
| Manager | `D:\RuyiData\components` |
| asr-shim | `C:\Users\张三\.ruyi-toolbox\components` |
| asr-stream | `C:\Users\张三\.ruyi-toolbox\components` |

Both scripts understand a separate `RUYI_TOOLBOX_COMPONENTS_DIR` override. The manager uses `RUYI_TOOLBOX_HOME`.

The disagreement is proven. The exact workbench behavior under this override was not independently checked because its repository is outside scope.

**Small repair**

Use the same directory-selection rules everywhere, including model-update and migration tools. Add a compatibility test covering default paths, custom homes and Chinese usernames.

### 7. Uninstalling an old speech installation unregisters the new one

**Where**

- `asr-shim/ruyi_asr_shim/registry.py:303–315` — `unregister`
- `asr-stream/ruyi_asr_stream/registry.py:232–240` — `unregister`
- `asr-shim/public/install.py:39–45` — existing ownership check in the portable installer

**Steps**

Install a speech component manually. Later let the manager take it over or install another copy. Return to the old folder and follow its uninstall instructions.

**What happens**

The old copy deletes the shared registration belonging to the newer installation. The newer files remain installed, but Ruyi loses their discovery record.

**Proof**

Both unregister functions call `unlink()` on the shared component record without reading its current `run.cwd` or executable. With simulated registration files, both requested deletion and returned success.

The portable shim installer already checks for this exact situation before calling `unregister`.

**Small repair**

Move the portable installer's ownership check into both registry implementations. Refuse to unregister a record belonging to another installation unless the user explicitly requests that operation.

### 8. Long recordings with extended silence can produce incorrect chapter boundaries

**Where**

- `audio-notes/ruyi_audio_notes/export.py:18–37` — `split`
- `audio-notes/ruyi_audio_notes/export.py:90–114` — `documents`
- `audio-notes/README.md:11` — documented splitting behavior

**Steps**

Record a 21-minute session with a long silent introduction. The first spoken sentence starts at 19:58 and ends at 20:03.

**What happens**

The first chapter ends at 20:00, but contains a sentence extending three seconds beyond its declared boundary. The second chapter is empty.

**Proof**

I passed that exact timeline to `split` with a duration of 1,260,000 milliseconds.

| Chapter | Declared interval | Assigned speech |
|---|---|---|
| 1 | 00:00–20:00 | 19:58–20:03 |
| 2 | 20:00–21:00 | None |

The algorithm examines silence following each sentence. It never considers the silence before the first remaining sentence.

**Small repair**

Include the initial silent interval when choosing a cut. Require every sentence assigned to a chapter to fit inside its declared interval. Test long leading silence and similarly long gaps later in a recording.

### 9. A full disk causes repeated download attempts

**Where**

- `manager/ruyi_manager/store.py:265–337` — `download`
- `manager/ruyi_manager/engine.py:264–282` — `Engine._room`

**Steps**

Start a model download. Another application consumes the remaining disk space after the manager's initial check.

**What happens**

A local disk-write failure is treated as a download failure. The manager repeatedly contacts the same source and then other mirrors.

**Proof**

I ran the download loop with three simulated successful HTTP sources and a simulated local `ENOSPC` error when opening the output file.

It attempted **nine downloads**, three per source, before returning `download_failed`. No actual network connections occurred.

The broad exception handler at line 321 catches local filesystem failures together with transport failures.

**Small repair**

Separate local storage operations from network retries. Immediately report disk-full, quota and permission errors with the affected installation location. Preserve the partial download for a later retry.

### 10. Cleanup reports space freed even when nothing was deleted

**Where**

- `manager/ruyi_manager/engine.py:73–85` — `Engine._discard`
- `manager/ruyi_manager/engine.py:416–422` — `Engine.clean`
- `manager/ruyi_manager/__main__.py:220–225,371–378` — cleanup reporting
- `manager/ruyi_manager/fsops.py:290–301` — `remove_tree`

**Steps**

Leave an interrupted download that another application has locked. Choose cleanup in the manager.

**What happens**

The manager counts the directory before deletion, ignores deletion errors and reports the original size as space freed.

A related problem occurs during uninstall. `_discard` reports successful disposal after renaming a directory even when its subsequent removal failed.

**Proof**

With a simulated 1 GiB download directory and a deletion operation that removed nothing, `clean()` returned `1073741824`.

With `remove_tree` explicitly returning `False`, `_discard()` returned `True` and recorded `discard:gone`.

**Small repair**

Check deletion results and report files remaining. Calculate removed bytes from the before-and-after directory sizes. For renamed versions awaiting deletion, tell the user that cleanup is pending.

## Review coverage and verification

### What I examined

I read `CLAUDE.md`, `README.md` and `docs/00-component-registry.md` first, followed by the relevant implementation and supporting documentation.

| Area | Paths examined |
|---|---|
| Manager | Installation, recovery, locking, registration, rollback, model reuse, downloads, diagnostics, removal and cleanup |
| asr-shim | Registry, HTTP service, audio decoding, model lifecycle, GPU queue, memory checks and portable installation |
| asr-stream | Registration, streaming sessions, offline recognition, model initialization, audio decoding and health reporting |
| audio-notes | Recording validation, Windows decoding, silence handling, progress recovery, cancellation and chapter export |
| scan-text | Job persistence, ordinary OCR workflow, partial batches, cancellation, temporary results and delivery |
| tools | Bundle selection, generated installer, model updates and migration registration paths |

### What I ran

- Read-only PowerShell file inspection, `rg` searches and Python source inspection.
- Small isolated Python scripts using `python -I -B -S -X utf8`, with selected function definitions extracted from the source.
- In-memory reproductions using synthetic WAV bytes, simulated job states, directory entries, HTTP responses, disk errors and deletion operations.
- A PowerShell reproduction of the bundle registration argument logic.

The final reproductions completed successfully and produced the results reported above. Two preliminary Python harness attempts failed because of missing or conflicting test substitutes. I corrected those harnesses and reran them successfully. An initial PowerShell output-encoding adjustment was rejected by the restricted shell, so I used UTF-8 Python reads.

### What I did not do

- No files changed, created or deleted in the workspace.
- No network access, downloads, servers, model loading, GPU use or real installation and removal operations.
- No access to secrets, credentials, personal recordings, browser data, chat data or excluded filenames.
- No examination of scan-text's table implementation.
- No full pytest runs. The selected reproductions avoided test caches, temporary installation directories and subprocess-heavy cases.
- No live microphone changes, real corporate proxy tests, power-loss tests or Windows Shell deletion tests.

**History limitation:** `.git` is a worktree pointer file. I did not follow it into repository metadata outside the permitted workspace. Consequently, I cannot reliably attribute these defects to particular commits or establish which already existed in published version 0.1.5.

## What looks solid

The strongest area is the manager's **normal installation and version-switching design**, especially `engine.py:135–166` and `home.py:302–332`. It stages new files, checks them at their final location, records the pending switch and atomically replaces the registration. That is a sensible foundation for recovering from interruption.

The GPU queue in `asr-shim/ruyi_asr_shim/ruyi_compute.py:154–226` also has a sound basic ownership model. It uses operating-system locks, releases tickets on exceptions and avoids taking ownership away from a live process solely because of elapsed time.

The audio and OCR job journals deserve credit as well. They recognize incomplete trailing records, retain reusable progress and verify finished artifacts before reporting them again.

I would preserve those designs and prioritize the four must-fix defects before release.