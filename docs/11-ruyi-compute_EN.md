# HyperLink Local Compute and Model Lifecycle

[中文](11-ruyi-compute.md) · **English**

Motion Engine 1.2 and ASR shim 0.2 share a first-come, first-served accelerator queue under the current user through `ruyi.compute.v1`. There is no resident scheduling service. Older tools can still run; only processes that support this mechanism participate in mutual exclusion. The workbench's own resource scheduling continues to handle conflicts between agents. Before actually loading a model, a component acquires the right to use the device in its own process. Therefore, after the workbench stops waiting, an asynchronous motion task that is still inferring continues to hold the device.

## Inspect and Control

- `kimodo_info.compute` and `compute` in the ASR `GET /health` response show `state` (idle, busy, or unavailable), `owner` (motion, editor, or asr), the number of waiters, and the distribution by role. Do not load torch to check status. ASR additionally reports `handoffCount` and the pre-check digest of the current model.
- `kimodo_generate` and `kimodo_score` select the device automatically by default. An explicit `device: "cpu"` skips the GPU queue and restricts this worker process to CPU. `device: "cuda"` requires available CUDA and sufficient VRAM. `compute` in the result reports `device`, `waitedMs`, `encoder`, and the pre-check. You can still request cancellation through `kimodo_cancel` while queued or inferring. A waiting job revokes its ticket; a job that has started execution cancels at the next progress checkpoint. Within one studio, tasks remain serialized by the existing worker lock; a task waiting for a local worker has not entered the device queue.
- The editor holds the accelerator until it exits. ASR actively releases an idle model when someone else is queued. During transcription, it first completes the current request, then releases. The next request reloads on demand. Keep `POST /v1/unload` for manual release, and keep the existing idle timer. An idle duration of 0 only disables timed unload; ASR still actively yields. From asr-shim 0.2.6 on it does not have to yield when there is memory for both, see "Speech and motion on the card at the same time".
- When a process terminates, the operating system releases the file lock, and the next participant cleans up stale tickets. A wait timeout does not take the device held by an active process and does not terminate any external process.

## Optional Local Settings

| Environment variable | Default | Meaning |
|---|---|---|
| RUYI_COMPUTE_HOME | `~/.ruyi-toolbox/compute-v1` | Absolute path to a private local directory. Participants must use the same path. The directory contains only empty registration locks and random ticket files; it does not store audio, video, prompts, model names, project paths, or tokens |
| RUYI_GPU_WAIT_SEC | 300 | Wait limit for motion and the editor, 0–1800 seconds. After a timeout, report busy; CPU requires an explicit user choice |
| RUYI_ASR_GPU_WAIT_SEC | 10 | ASR wait limit, 0–300 seconds. On timeout, queue unavailability, or insufficient VRAM, fall back to CPU. A request with `X-Ruyi-No-Room` waits 0.3 seconds for the card at most, see "The answer when there is no room" |
| RUYI_ASR_GPU_SHARE | 1 | 0: ASR does not look at the memory and yields to every waiter, as up to asr-shim 0.2.5 |
| RUYI_GPU_RESERVE_MIB | 512 | VRAM reserved in addition to the estimate, 0–65536 MiB |
| RUYI_MOTION_ESTIMATE_MIB | generate 2048, score 1536 | Adjust the estimate by workload, 1–65536 MiB. When GPU text encoding is selected, estimate an additional 16384 MiB |

The pre-check reads the current available CUDA VRAM after acquiring the device. Do not claim verification passed without a check result. ASR follows the model selection strategy and estimates 0.6B at 2200 MiB, 1.7B at 4800 MiB, and doubles for float32. Thresholds are estimates and cannot guarantee that any input will not exceed memory. Other running software can also request VRAM. Even with caching disabled, the CUDA context itself may still occupy a small amount of VRAM.

On Windows the torch reading does not see what other programs hold (measured: another program took 3 GB, torch still reported 15019 MiB free, the driver went from 14273 to 10969). With exactly one NVIDIA card the preflight also reads the free memory of the whole card from `nvml.dll` (`libnvidia-ml.so.1` on Linux) and takes the smaller of both readings. More than one NVIDIA card, AMD (ROCm builds of torch), Linux without the library, WSL: the torch reading alone, as before. When torch cannot read, the value stays unknown; the other reading does not stand in for it. The driver reading is below the torch one even with no other program (750 and 900 MiB were measured), so a very tight job may be without room one step earlier than before: a motion is then refused and runs on the CPU only if the request says device=cpu (only its text encoder moves there by itself), and ASR moves to the CPU. If the driver fails, the torch reading counts alone. The queue and its tickets are unchanged, so old and new sides work together; if only one side is updated, only that side sees other programs.

## Speech and motion on the card at the same time (from asr-shim 0.2.6 on)

Only on a computer with exactly one NVIDIA card whose memory can be read. AMD cards, several NVIDIA cards, and memory that cannot be read follow the old rules above. Holding two at once needs no update of the motion engine, and the tickets and the queue are unchanged (`ruyi_compute.py` later gained the reading described above).

The free memory of the whole card is read through `nvml.dll`, so what other programs use is counted. "What the other one needs" below is 2048 MiB.

- **The model is loaded and somebody queues.** If at least "what the other one needs + the 512 kept in reserve + 512 + what ASR itself may still grow by" is free, ASR only gives up its ticket and keeps the model. The other one starts as usual and checks the memory itself as usual. If there is less, ASR unloads as before. If GPU text encoding would fit once ASR is gone (18944 MiB free), "what the other one needs" is 18432 MiB. A 24 GB card therefore still makes ASR leave at times.
- **Somebody uses the card and the model is not loaded.** If at least "what ASR needs + what the other one needs + 1024" is free, the model is loaded beside it, without a ticket. How much the other one has already loaded cannot be seen, so it always counts as not loaded yet. If `RUYI_KIMODO_ENCODER` is set, "what the other one needs" is 18432 MiB.
- **As soon as the queue is empty, ASR takes a ticket again.** Only then does the next motion wait until ASR has looked at the memory.
- **Without a ticket, an idle model is unloaded when less than 512 MiB are free twice in a row.** If somebody else is waiting too, the limit is 1536 MiB, or 2560 MiB while the editor has the card.
- **If the memory runs out all the same**, the sentence is not lost: the model leaves, and the rules for "no room" apply. For the next 10 minutes it does not join anybody on the card and uses it only when the queue is empty; once it has held a ticket, this limit is gone.
- **If the one in the queue is another ASR**, the old rules apply.

Two things to know:

- `RUYI_KIMODO_ENCODER`, `RUYI_MOTION_ESTIMATE_MIB` and `RUYI_GPU_RESERVE_MIB` of the motion engine have to be set for the whole user account, otherwise ASR does not see them. If they stand only in the engine's own registration, ASR uses the numbers above, and a motion may fail for lack of memory.
- After the queue became empty and before ASR has its ticket again, a motion does not wait for ASR to look at the memory. This is half a second as a rule; during a transcription it lasts until that one is finished. If other programs have just taken more memory, its check may fail.

### The answer when there is no room

A transcription request may carry `X-Ruyi-No-Room`. It then waits 0.3 seconds for the card at most, whatever the length of the recording:

| Value | When there is no room |
|---|---|
| `refuse` | Nothing is computed on the processor; the answer is 503 with `error.type` `no_room`. For callers with something faster, for example a recogniser that needs only the processor |
| `processor` | Computed on the processor at once. Not with an AMD card, where it waits for the card as before: with the torch for AMD, one sentence takes minutes on the processor |
| no such header | As before: wait for the card up to `RUYI_ASR_GPU_WAIT_SEC` seconds, then use the processor. Never `no_room` |

The 0.3 seconds are the wait for the card only. Two more things can make the answer later:

- **Another request is in front.** One recording is transcribed at a time, first come, first served. If the one in front is being computed on the card, `refuse` waits until it is done. If that one waits for the card itself, or is being computed on the processor for lack of room, `refuse` gets 503 after 0.3 seconds at most. `processor` always waits its turn.
- **The first sentence after the service has started.** torch has to be loaded first, which takes seconds. On a computer with exactly one NVIDIA card, `refuse` gets its 503 without waiting for that, unless a request in front is loading it.

If other programs fill the memory while ASR has the ticket and is moving the model to the card or computing, that is a lack of room as well: `refuse` gets 503.

A processor chosen by the user, or a computer without a usable card, is not a lack of room; the text is returned as usual. There are two exceptions, in which `refuse` gets 503:

- The card is too small for the model even when it is empty. The answer is 503 every time; use another recogniser.
- The driver is too old for torch, no model is loaded, and the card has no room at that moment.

If a copy is already loaded on the processor:

- `refuse` first looks at the card, moves there if there is room, and gets 503 if there is none. Where the memory cannot be read, nobody can say whether there is room, and the copy at hand gives the text. With an AMD card it tries the card once more and gets 503 if that fails.
- All other requests use the copy at hand. If it is on the processor because it did not get its turn in the queue, it moves back by itself once the card has had room for 5 seconds. If other programs had filled the memory, it stays until the idle unload, as before.

`compute.model.beside` in `/health` is `true` while the model is on the card and somebody else has the ticket. All other fields are unchanged.

## Scope

One machine uses one queue per user, with at most 64 tickets. Use a local filesystem that supports operating system file locks. Multiple GPUs use a conservative serial policy. CPU does not enter the queue; upstream manual CLIs, other users, independent third-party programs, and accelerators that do not use the CUDA interface are not subject to it. Paging any model across processes or migrating it mid-inference is not implemented.

The two independent installation packages each bundle the same copy of `ruyi_compute.py`, which depends only on the standard library. Synchronize both copies when updating. Set `RUYI_MOTION_SOURCE` to the motion engine source directory to check whether the two copies match. `asr-shim/tests/test_compute.py` checks process crashes, ticket revocation, ASR yielding, and similar behavior. `test_beside.py` checks use at the same time on an invented card, also together with published versions.
