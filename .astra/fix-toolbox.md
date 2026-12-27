**All ten findings repaired.** The changes are in the working tree of `E:\Claude\worktrees\tb-hunt`. Nothing was staged, committed or pushed.

I reproduced all ten findings with failing regression tests before repairing them. The final runs produced **797 passed tests, 522 passed subtests, seven skips and one deliberately excluded LAN test**.

## 1. Deletion through junctions — repaired

**Red before:** Recovery deleted a synthetic personal file through a real Windows junction. Uninstallation handed a redirected work directory to the mock recycler. Six unrelated files disappeared during recovery, cleanup and uninstallation. A simulated nested mount was also removed.

Additional tests reproduced the packager’s unrestricted `/MIR` cleanup, model-update path resolution through a junction, unrelated job-file deletion and the shim’s shared temporary-file prefix cleanup.

**Changes**

| File | Lines and functions |
|---|---|
| `manager/ruyi_manager/fsops.py` | 150, 232–289, 315–427 · `write_atomic`, `plain`, `contents`, `remove_tree`, `recycle_problem`, `to_recycle_bin` |
| `manager/ruyi_manager/cleanup.py` | 1–76 · New ownership inventories, staging and legacy installation recognition |
| `manager/ruyi_manager/engine.py` | 35–108, 122–191, 230–250, 363–375, 412–476 · Recovery, installation, pruning, removal and cleanup |
| `manager/ruyi_manager/home.py` | 40–49, 90–129, 150–176, 344–354 · Root ownership, probes, staging, enumeration and registration removal |
| `manager/ruyi_manager/settle.py` | 22–63 · Manager self-installation and previous-copy disposal |
| `manager/ruyi_manager/package.py` | 236 · Reserve the ownership inventory filename |
| `manager/ruyi_manager/store.py` | 163–198, 309–330 · Download ownership and safe cleanup |
| `asr-shim/scripts/install.ps1` | 108–128 · Preserve previous virtual environments |
| `asr-stream/scripts/install.ps1` | 62–82 · Same protection |
| `asr-shim/scripts/download-model.ps1` | 58–82 · Preserve recognized empty model files |
| `asr-stream/scripts/download-model.ps1` | 68–125 and download branches · Unique extraction directories and preserved previous models |
| `tools/package-bundle.ps1` | 297–309, 948–991, 1198–1205, 1393–1407 · Child lifecycle, owned staging, guarded cleanup and output preservation |
| `tools/model_update.py` | 19–73 and `apply` · Path checks and manifest-limited rollback |
| `audio-notes/ruyi_audio_notes/cleanup.py` | 1–58 · New guarded job cleanup |
| `audio-notes/ruyi_audio_notes/jobs.py`, `work.py` | 90–96, 269–290 and 179–198 · Guarded deletion calls |
| `scan-text/ruyi_scan_text/cleanup.py` | 1–73 · Guarded OCR output cleanup |
| `asr-shim/ruyi_asr_shim/audio.py` | 221–223 · Retain compatibility hook without sweeping shared temporary files |

New installations receive ownership inventories. Older installations can be recognized using their existing component, file, runtime and model manifests. Unmarked downloads are preserved. Recreating a virtual environment or replacing an incomplete extracted model preserves the previous folder under a backup name.

**Visible messages**

- `路径包含链接、挂载点或无法检查，已保留 / Unsafe path, kept`
- `无法确认全部文件的归属 / Unrecognized work files`
- `旧环境已保留 / Previous environment saved`
- `旧模型已保留 / Previous model saved`

**Tests:** `manager/tests/test_cleanup.py:27–65,106–158`, both studio components’ `tests/test_safe_cleanup.py`, `tools/tests/test_cleanup.py:12–60`, `asr-shim/tests/test_audio.py:114–124`.

**Still needs real-machine verification:** Windows volume mount points, locked files on removable drives, actual Recycle Bin behavior, and full-size installations upgraded from published 0.1.5. I tested junctions with disposable data and mocked recycling. I did not perform a real Shell deletion. The checks are path-based, so I cannot guarantee protection against a deliberately timed concurrent path replacement.

## 2. Incomplete speech recordings — repaired

**Red before:** Both HTTP services returned 200 for a WAV declaring two seconds but containing only one second.

**Changes**

- `asr-shim/ruyi_asr_shim/audio.py:34–40,89–165` · `IncompleteAudio`, `decode_to_mono16k`, `_decode_wav_stdlib`.
- `asr-shim/ruyi_asr_shim/server.py:439–546` · `_transcribe`.
- `asr-stream/ruyi_asr_stream/audio.py:30–94` · `IncompleteAudio`, `decode_wav_to_mono16k`.
- `asr-stream/ruyi_asr_stream/server.py:313–366` · `_transcriptions`.

Both decoders compare received PCM bytes against the declared frame count. The shim preserves this error through its soundfile fallback.

Both services now return HTTP 400 with `error.type = incomplete_audio`. A usable prefix receives one recognition attempt, with its result returned separately as `partial`. No successful transcription or HyperLink receipt is emitted.

I chose a **30-second maximum prefix** for this optional recovery. Empty or longer incomplete recordings receive the warning without additional inference.

**Visible message**

> 录音未收全。返回的文字仅来自已收到的部分。  
> Incomplete recording. Any transcript is partial.

**Tests:** `asr-shim/tests/test_server.py:183`, `asr-stream/tests/test_offline.py:147`, and both new `tests/test_incomplete.py:10` suites. Cases include missing frames, incomplete stereo frames, empty data and long prefixes.

**Still needs real-machine verification:** Actual Qwen and SenseVoice behavior on incomplete microphone recordings, recognition cost, and whether the workbench presents `partial` appropriately. I did not load models. This repair specifically detects incomplete PCM WAV data.

## 3. OCR deletion reported as successful — repaired

**Red before:** A completed mixed batch returned `ok: true` despite `forget()` reporting `"stays"`. Temporary text retrieval discarded a failed `vanish()` result.

**Changes**

`scan-text/ruyi_scan_text/server.py`

- Line 350 · `_clear` handles unsuccessful deletion before the completed-batch response.
- Line 354 · Returns `scan.text_kept` with an actionable warning.
- Lines 388–389 · `read` preserves the successfully retrieved text and reports `deletionPending: true` when immediate deletion fails.

Completed documents remain available. The existing deferred cleanup mechanism remains in use.

**Visible messages**

> 半截文字还没能删掉。已完成的文件不受影响，请稍后再次停止。  
> Partial text remains. Finished documents are unaffected. Retry cancellation later.

> 临时文字尚未删除，稍后会重试。  
> Temporary text remains. Cleanup will retry.

**Tests:** `scan-text/tests/test_retention.py:6,15`, `tests/test_service.py:1463`, `tests/test_safe_cleanup.py:7,19`.

The initial full run caught two regressions involving existing warning wording and cleanup timing. I corrected both. The complete rerun passed.

### Exact scan-text coordination notes

In addition to the `server.py` lines above, I changed individual deletion-related calls and imports in the following shared files to satisfy the folder-safety requirement.

| File | Current affected lines |
|---|---|
| `jobs.py` | 25–26, 95, 270–272, 275, 277, 279, 286, 288, 340, 347, 373–374, 384 |
| `work.py` | 17, 263, 276–277, 296, 302, 310 |

The new implementation is isolated in `cleanup.py`. I made no changes to `grid.py`, `cells.py`, `tables.py`, `draft.py` or `words.py`, and changed no table-recognition logic.

**Still needs real-machine verification:** Locked OCR output during mixed-batch cancellation and temporary retrieval with actual antivirus or synchronization software. Windows file-lock tests passed here.

## 4. Missing advertised speech capability — repaired

**Red before:** The manager returned `passed` when the registration advertised streaming and whole-sentence recognition but `/health` returned `offline: null`.

**Changes:** `manager/ruyi_manager/doctor.py:187–217`, `start_service`.

When both capabilities are advertised, startup verification now requires the health response to confirm the matching offline model. A missing or different model fails the check with `offline_unavailable`. Streaming-only registrations remain valid.

I chose to reject the degraded installation during verification, preserving the existing version-switching behavior.

**Visible message**

> 整句识别模型未就绪，请检查模型文件和可用内存。  
> Offline recognition unavailable. Check model files and memory.

**Test:** `manager/tests/test_capabilities.py:7`.

**Still needs real-machine verification:** Force SenseVoice initialization failure while Zipformer continues operating, then check installation, rollback and the manager’s diagnostic output.

## 5. Invalid streaming bundle selection — repaired

**Red before:** PowerShell accepted an offline-only selection and constructed registration arguments without the required streaming model.

**Changes:** `tools/package-bundle.ps1:111–116,996–1026,1784–1798`.

Both the planner and registration argument builder reject offline-only selection. The GUI disables and clears the optional selection when streaming is omitted. Model lookup also checks the correct slot.

With streaming included alone, setup registers streaming alone. With neither model included, destination-side downloading retains its existing behavior.

**Visible messages**

- `请先选择流式模型 / Select a streaming model first.`
- `不带；仅当流式模型也不带时，目标机器才会尝试下载`
- English meaning: the destination attempts downloading when the streaming model is also omitted.

**Test:** `tools/tests/test_pair.py:11–29`, exercising actual PowerShell selection and registration logic.

**Still needs real-machine verification:** Interactive WinForms selection changes and an installation from each supported combination. No model downloads were attempted.

## 6. Registration locations disagree — repaired

**Red before:** Both speech registries and the migration planner ignored a custom toolbox home. The manager ignored an explicitly selected components directory.

**Changes**

- `manager/ruyi_manager/home.py:33–37` · `default_records`.
- `asr-shim/ruyi_asr_shim/registry.py:47–52` · `components_dir`.
- `asr-stream/ruyi_asr_stream/registry.py:44–49` · `components_dir`.
- `tools/plan_component_move.py:173–177` · `main`.
- `tools/package-bundle.ps1:1466–1475` · `Get-ModelUpdateSetupText`.

The common precedence is now:

1. `RUYI_TOOLBOX_COMPONENTS_DIR`
2. `RUYI_TOOLBOX_HOME\components`
3. `%USERPROFILE%\.ruyi-toolbox\components`

**Visible behavior:** 登记、迁移和模型更新使用同一目录。 / Registration, migration and model updates use the same directory.

There is no new dialog. Existing default registrations remain discoverable.

**Tests:** Both `tests/test_registration_safety.py:10`, `manager/tests/test_records.py:6`, `tools/tests/test_pair.py:32`, `tools/tests/test_model_update.py:129`.

The generated PowerShell model-update installer passed using both selection methods.

**Still needs real-machine verification:** Workbench discovery under a custom home and a Chinese Windows username. The workbench repository was outside the task scope.

## 7. Old installation unregisters the new one — repaired

**Red before:** Both unregister functions returned success and deleted a record belonging to a different installation.

**Changes**

- `asr-shim/ruyi_asr_shim/registry.py:303–325` · `unregister`.
- `asr-stream/ruyi_asr_stream/registry.py:232–255` · `unregister`.

Removal now checks the component identifier, management ownership, executable and working directory. Foreign, managed or unreadable records are preserved. An absent registration remains a successful no-op.

**Visible messages**

> 登记属于另一份安装，已保留。  
> Another installation is registered. Record kept.

> 无法确认登记归属，已保留。  
> Unknown registration owner. Record kept.

**Tests:** Both `tests/test_registration_safety.py:20`. Existing successful-unregistration tests were adjusted to use their fixture’s registered interpreter identity.

**Still needs real-machine verification:** Manual installation followed by manager takeover, portable installation relocation, and running the old installation’s uninstall instructions.

## 8. Chapter boundaries during extended silence — repaired

**Red before:** The sentence spanning 19:58–20:03 was assigned to a chapter ending at 20:00.

**Changes:** `audio-notes/ruyi_audio_notes/export.py:18–37`, `split`.

The algorithm considers silence before the first remaining sentence. An unusually long sentence spanning the entire preferred cutting window remains intact.

**Visible behavior:** 章节不会在一句话中间结束。 / Chapters no longer end in the middle of an assigned sentence.

No new UI message was necessary.

**Test:** `audio-notes/tests/test_export.py:32–38`, alongside the existing randomized chapter, silence, subtitle and export tests.

**Still needs real-machine verification:** Export a real long recording with delayed speech and lengthy pauses, then compare chapter intervals against JSON and subtitle timestamps.

## 9. Disk failure repeatedly triggers downloads — repaired

**Red before:** A simulated local `ENOSPC` caused three attempts at one source and ended as `download_failed`. An additional test demonstrated that failed synchronization could replace an earlier partial download.

**Changes:** `manager/ruyi_manager/store.py:284–400`, `length`, `download`, `_download` and the transport interruption handling.

Local storage errors terminate the download immediately. Transport interruptions retain their retry behavior. Replacement downloads must finish writing and synchronizing successfully before replacing the resumable partial.

An existing unmarked partial from an older installation is preserved, with a separate owned download location available for the update.

**Visible messages**

- `磁盘空间或配额不足 / Disk or quota full`
- `无法写入下载目录 / Storage error`

The message includes the affected download directory.

**Tests:** `manager/tests/test_cleanup.py:85–104,140–177`. Existing mirror, interrupted-transfer and resume tests also passed.

**Still needs real-machine verification:** Actual quota exhaustion, permission changes, drive removal and disk-full conditions during large model downloads.

## 10. Cleanup overstates freed space — repaired

**Red before:** A locked four-byte fixture produced a report of four bytes freed. `_discard()` returned `True` when the deletion helper explicitly returned `False`.

**Changes**

- `manager/ruyi_manager/engine.py:71–108,363–375,412–476` · `_empty_staging`, `_discard`, `prune`, `_remove`, `clean`.
- `manager/ruyi_manager/store.py:163–198` · `clear_download`, `forget_downloads`.
- `manager/ruyi_manager/__main__.py:225,280–284,382` · Interactive and command-line cleanup reporting.

The manager counts successfully removed download files, reports remaining files and does not emit `discard:gone` after failed disposal. Unknown files remain untouched.

**Visible messages**

- `已清理 / Removed`
- `仍有文件，未清理 / Files remain`
- `旧版本尚未清理 / Cleanup pending`

**Tests:** `manager/tests/test_cleanup.py:67–84,122–139`.

**Still needs real-machine verification:** Locked downloads, partial cleanup and delayed removal of an installed version held open by another process. Reported bytes are removed file sizes. Physical free-space changes can differ with hard links and filesystem allocation.

## Final verification

I used `python -m pytest -q` from the respective component directories, with at most two suites running concurrently. Test temporary storage was redirected inside the worktree. External downloads and package installation were disabled.

| Component | Passed | Passed subtests | Skipped / excluded |
|---|---:|---:|---:|
| manager | 106 | 240 | 0 |
| asr-shim | 274 | 86 | 1 skipped |
| asr-stream | 90 | 4 | 1 excluded |
| audio-notes | 72 | 40 | 0 |
| scan-text | 200 | 152 | 6 skipped |
| tools | 55 | 0 | 0 |
| **Total** | **797** | **522** | **7 skipped, 1 excluded** |

Every final suite exited successfully.

The asr-stream command additionally used `-k "not test_binds_loopback_only"` because that existing test resolves and connects to the machine’s LAN address. Local test servers used loopback and synthetic backends.

Additional verification:

- `git diff --check` passed.
- Modified PowerShell scripts were checked for UTF-8 BOM and CRLF.
- Windows PowerShell 5.1 syntax, generated setup scripts and packager tests passed.
- Manager interruption, recovery, update and rollback tests passed.
- A simulated legacy installation without the new ownership inventory updated, rolled back and uninstalled successfully.
- The staging index remains unchanged.

### Environment limitations and remaining artifacts

Python 3.13’s private temporary-directory permissions caused initial test failures under the restricted Windows account. I used a test-session-only temporary-directory workaround inside the worktree. It was removed after testing.

Automatic shell approval rejected a cleanup attempt and two combined editing commands containing process or deletion operations. I completed the source edits through narrower, non-executing file edits where appropriate. The packager’s process cleanup now retains its own child handle, and the cancellation test no longer enumerates unrelated processes.

**Seven inaccessible temporary directories remain** under `.hunt-tmp`. Windows returned `WinError 5`, and Git reports permission warnings when enumerating them.

- Six `ruyi 管理器-*` directories from the initial failed fixtures.
- `tmpglhvmvtm\独立模型目录\.ruyi-model-4spvsphi` from the initial isolated model-update test.

I removed the accessible test fixtures, temporary logs and helper files I created. I did not change permissions or attempt elevation to remove the inaccessible directories.

### What I did not do

- No commit, staging, push or publication.
- No version bump. The manager version remains `0.1.5` for the release owner to update.
- No new dependency, model download or external network request.
- No real GPU inference, microphone recording, live workbench integration or personal-data deletion.
- No motion-engine code.
- No changes to the scan-text table algorithms.
- No testing against an actual published 0.1.5 installation image.

The working tree contains **38 modified tracked files and 15 new source or test files**, ready for the coordinating agent to review.