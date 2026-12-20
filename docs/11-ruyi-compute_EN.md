# HyperLink Local Compute and Model Lifecycle

[中文](11-ruyi-compute.md) · **English**

Motion Engine 1.2 and ASR shim 0.2 share a first-come, first-served accelerator queue under the current user through `ruyi.compute.v1`. There is no resident scheduling service. Older tools can still run; only processes that support this mechanism participate in mutual exclusion. The workbench's own resource scheduling continues to handle conflicts between agents. Before actually loading a model, a component acquires the right to use the device in its own process. Therefore, after the workbench stops waiting, an asynchronous motion task that is still inferring continues to hold the device.

## Inspect and Control

- `kimodo_info.compute` and `compute` in the ASR `GET /health` response show `state` (idle, busy, or unavailable), `owner` (motion, editor, or asr), the number of waiters, and the distribution by role. Do not load torch to check status. ASR additionally reports `handoffCount` and the pre-check digest of the current model.
- `kimodo_generate` and `kimodo_score` select the device automatically by default. An explicit `device: "cpu"` skips the GPU queue and restricts this worker process to CPU. `device: "cuda"` requires available CUDA and sufficient VRAM. `compute` in the result reports `device`, `waitedMs`, `encoder`, and the pre-check. You can still request cancellation through `kimodo_cancel` while queued or inferring. A waiting job revokes its ticket; a job that has started execution cancels at the next progress checkpoint. Within one studio, tasks remain serialized by the existing worker lock; a task waiting for a local worker has not entered the device queue.
- The editor holds the accelerator until it exits. ASR actively releases an idle model when someone else is queued. During transcription, it first completes the current request, then releases. The next request reloads on demand. Keep `POST /v1/unload` for manual release, and keep the existing idle timer. An idle duration of 0 only disables timed unload; ASR still actively yields.
- When a process terminates, the operating system releases the file lock, and the next participant cleans up stale tickets. A wait timeout does not take the device held by an active process and does not terminate any external process.

## Optional Local Settings

| Environment variable | Default | Meaning |
|---|---|---|
| RUYI_COMPUTE_HOME | `~/.ruyi-toolbox/compute-v1` | Absolute path to a private local directory. Participants must use the same path. The directory contains only empty registration locks and random ticket files; it does not store audio, video, prompts, model names, project paths, or tokens |
| RUYI_GPU_WAIT_SEC | 300 | Wait limit for motion and the editor, 0–1800 seconds. After a timeout, report busy; CPU requires an explicit user choice |
| RUYI_ASR_GPU_WAIT_SEC | 10 | ASR wait limit, 0–300 seconds. On timeout, queue unavailability, or insufficient VRAM, fall back to CPU |
| RUYI_GPU_RESERVE_MIB | 512 | VRAM reserved in addition to the estimate, 0–65536 MiB |
| RUYI_MOTION_ESTIMATE_MIB | generate 2048, score 1536 | Adjust the estimate by workload, 1–65536 MiB. When GPU text encoding is selected, estimate an additional 16384 MiB |

The pre-check reads the current available CUDA VRAM after acquiring the device. Do not claim verification passed without a check result. ASR follows the model selection strategy and estimates 0.6B at 2200 MiB, 1.7B at 4800 MiB, and doubles for float32. Thresholds are estimates and cannot guarantee that any input will not exceed memory. Other running software can also request VRAM. Even with caching disabled, the CUDA context itself may still occupy a small amount of VRAM.

One machine uses one queue per user, with at most 64 tickets. Use a local filesystem that supports operating system file locks. Multiple GPUs use a conservative serial policy. CPU does not enter the queue; upstream manual CLIs, other users, independent third-party programs, and accelerators that do not use the CUDA interface are not subject to it. Paging any model across processes or migrating it mid-inference is not implemented.

The two independent installation packages each bundle the same copy of `ruyi_compute.py`, which depends only on the standard library. Synchronize both copies when updating. Set `RUYI_MOTION_SOURCE` to the motion engine source directory to check whether the two copies match. `asr-shim/tests/test_compute.py` checks process crashes, ticket revocation, ASR yielding, and similar behavior.
