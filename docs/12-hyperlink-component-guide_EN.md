# 12 · Component Integration Guide

[中文](12-hyperlink-component-guide.md) · **English**

This article is for people who want to connect their own program to Ruyi Workbench.

**The guide in the workbench repository, [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md), is the single source for the HyperLink declaration and the delivery receipt.** There is no second copy here.
This article covers the toolbox side only: how to register, what a service must do, how to share the graphics card, and what to check before you submit. All fields of the registration file are in [Component registration](00-component-registry_EN.md).

> From workbench 3.1 on, a new kind of component needs **no change in the workbench**: add a `hyperlink` declaration to the registration file. Older workbenches ignore it and use the component as a normal MCP server.

There are four levels. You can stop at any of them, and none needs a change in the workbench.

| Level | What you get | How |
|---|---|---|
| 1 Registration | Found, started, disabled and closed together with the workbench | Section 1 |
| 2 Waiting | The workbench waits for a job, finds it again after a disconnection or restart, and can stop it | Declare `tools`, see the [workbench guide](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md) |
| 3 Shared graphics card | Your jobs and the GPU jobs of other components do not start at the same time | Write `gpu` in the declaration. To join the queue directly, see section 3 |
| 4 Project history | Results can be played, compared, selected and placed on the timeline | Declare `studio` and `files` and return `rlink` when done, see the [workbench guide](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md) |

Levels 2 to 4 are open to components with `kind: "mcp"`. The receipt of the speech recognition service is built into the workbench, see section 4.

## 1. Registration

### First choose a type

- **Tools for the model to call**: `kind: "mcp"`. Write a standard stdio MCP service. Most new components choose this.
- **Speech recognition**: `kind: "service"`, write `asr` or `asr-stream` in `provides`.
- `kind: "worker"` is only for `motion-reference`; other components are ignored.

The workbench skips capability types it does not recognize, so writing a new type such as `tts` reports no error and has no effect.

### Write the registration file

Before registering, run a self-check: the program can start, dependencies can be imported, and all model files are present. If the self-check fails, do not register. State the reason directly.

```python
import json, os, sys, time
from pathlib import Path

COMPONENT = "my-tool"                     # lowercase letters, numbers and hyphens, consistent with the filename
HOME = Path(__file__).resolve().parent
FOLDER = Path.home() / ".ruyi-toolbox" / "components"


def register():
    row = {
        "schema": 1, "id": COMPONENT, "kind": "mcp", "name": "My Tool", "version": "0.1.0",
        "run": {"command": sys.executable, "args": ["-m", "my_tool"], "cwd": str(HOME), "env": {}},
        "mcp": {"transport": "stdio"},
        "storesText": True,               # does it keep words of the user on disk? Logs and caches count
        "sendsOut": False,                # does anything handed to it leave this computer?
        "needs": {"workbench": "3.1.0", "contract": [1, 1]},
        "licences": [{"part": "code", "name": COMPONENT, "licence": "Apache-2.0"}],   # one more row for each model
        "registeredAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
    }
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = FOLDER / f".{COMPONENT}.{os.getpid()}.tmp"
    draft.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(draft, FOLDER / f"{COMPONENT}.json")


def unregister():
    (FOLDER / f"{COMPONENT}.json").unlink(missing_ok=True)
```

Every component states `storesText`, `sendsOut`, `needs` and `licences`. Read your own code before you fill them in; see [registry §2.5](00-component-registry_EN.md). What is missing counts as the most careful answer.

Common errors:

- `command` and `cwd` must be existing absolute paths. The workbench does not go through a command-line interpreter and does not expand `%variable%`.
- Use UTF-8 without BOM for the file.
- Do not put secrets in `env` or `args`.
- Re-register after moving the directory. The old path is treated as not installed.
- `id` uses only lowercase letters, digits, and hyphens, starts with a letter or digit, has at most 40 characters, and matches the file name.
- The registration file must not exceed 32 KB. The workbench reads at most 20 components.

### Confirm the connection

1. Restart the workbench and open Add-on components in Settings. The component should appear in the list and show its status.
2. MCP component: start a new conversation and have the model call one of its tools.
3. If it does not appear, search for `toolbox_component_skip` in `logs` under the data directory (default `%USERPROFILE%\.ruyi-workbench`). The `reason` after it is why it was skipped; for example, `run.command-missing` means the program path does not exist.

### Service components

In addition to the common fields above, a service must specify the port, health check, and capabilities it provides:

```json
{
  "kind": "service",
  "service": { "port": 8790, "portEnv": "RUYI_ASR_PORT", "health": "/health", "component": "ruyi-asr-shim" },
  "provides": [{ "type": "asr", "basePath": "/v1", "model": "qwen3-asr-0.6b", "protocol": "transcriptions" }]
}
```

- `port` must be at least 1024. `component` must match the `component` returned by the health check. The workbench uses it to confirm that your program is on that port.
- Every item in `provides` must have `model`; a missing one is ignored directly and produces no error.
- For the format of real-time recognition and the remaining fields, see [Component registration section 2.2](00-component-registry_EN.md#22-kind-service--a-small-resident-http-service-on-the-local-machine).

The service program itself must do the following:

- Listen only on `127.0.0.1`. Reject requests with an `Origin` header and other `Host` headers.
- Use the environment variable specified by `portEnv` for the port.
- Return immediately from the health check without loading the model.
- Watch `RUYI_TOOLBOX_PARENT_PID`. Exit if the workbench is gone.
- On startup failure, exit immediately and write one explanatory sentence to stderr. Do not write user content to logs.

## 2. Able to run for a long time

If a call takes more than a few dozen seconds, do not keep the model waiting. Return an id at once, and offer one tool to query and one to stop.
Declare which tool submits, which one queries and which one stops. The workbench then does the waiting and finds the job again after a disconnection.

State words, id rules, the request key and the form of errors are in the [workbench guide](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md).
A complete example to start from is `dev-harness/lib/fake-voice-component.js` in the workbench repository. The local voice that ships with the workbench (`ruyi-workbench/components/voice`) is a real component.

The toolbox asks for three more things:

- Files stay in the component's own work folder. Say so before you overwrite a file.
- Error messages say what is wrong and how to fix it. The model retries from them.
- After the program was killed, a query for the same id either continues the job or clearly reports failure. It must not say "running" forever.

## 3. GPU queuing

With `gpu: true` in the declaration, your jobs queue: while one of them runs, the workbench does not start a GPU job of another component. That needs no other code and no role name. When a job counts as finished, and after how much silence the card is given back, is in the [workbench guide](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md).

To follow the same rule outside the workbench, or to stand in one queue with speech recognition and the motion engine, join `ruyi.compute.v1`: copy [`asr-shim/ruyi_asr_shim/ruyi_compute.py`](../asr-shim/ruyi_asr_shim/ruyi_compute.py). It uses only the Python standard library.
Also offer a tool with `role: "info"` whose answer contains `compute`. Without it, the workbench still lets only one job through at a time.

`gpu` alone does nothing about models that already sit in GPU memory: speech recognition keeps its model for 10 minutes by default and gives way only to someone waiting in the `ruyi.compute.v1` queue. It keeps 2048 MiB free for a waiting `motion` or `editor` and stays if it can (see [document 11](11-ruyi-compute_EN.md)); for another `asr` it always gives way. A component that needs much memory should join the queue.

```python
from ruyi_compute import Lease, preflight

lease = Lease("asr").acquire(timeout=300, progress=print)   # Queue; raise TimeoutError on timeout
try:
    import torch
    room = preflight(torch, need_mib=2200)                  # Check GPU memory only after obtaining the ticket
    if not room["fits"]:
        raise MemoryError("Insufficient GPU memory; please use CPU instead")
    ...                                                     # Load the model and compute
finally:
    lease.release()
```

- Take a ticket first, then load the model. Loading first defeats the purpose of queuing.
- When idle, check `lease.contended()`. If someone is waiting, unload the model and return the ticket.
- If a process exits unexpectedly, the system releases the file lock; no extra cleanup is needed.
- Do not write another kind of lock yourself, and do not terminate other processes.

The queue currently knows only the roles `motion`, `asr`, and `editor`. Other names are rejected by `Lease`; adding a name only in your own copy does not work either, because other components cannot see your ticket. If you need a new role, submit an issue and add the name to the same file for all components.

## 4. Result receipt

A receipt is the `rlink` object in the return value. It says what a result was made from and what was checked.

- **MCP components**: declare `studio` and `files` and return `rlink` when the job is done, in the form the [workbench guide](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md) describes.
  You choose the file types and check names. Nothing has to be registered or changed in the protocol or the workbench.
- **The speech recognition service**: `asr-shim` negotiates with the request header `X-Ruyi-HyperLink: 1`. Without it, the response stays as it was.
  Reference: [`asr-shim/ruyi_asr_shim/hyperlink.py`](../asr-shim/ruyi_asr_shim/hyperlink.py), under 90 lines. Other services have no receipt yet; make them MCP servers if you need one.

Rules for both:

- **Report only checks you made.** Otherwise write `not_checked`, never "passed".
- Compute digests from the bytes of the real file. The workbench checks them again.
- Time ranges start at 0, exclude the end, and state their precision.
- No prompts, transcripts, keys or full local paths in a receipt.
- A receipt is not a permission. Writing files or importing into a project still needs the user's consent.

[`ruyi-hyperlink-v1.schema.json`](ruyi-hyperlink-v1.schema.json) describes only the three receipts built into the workbench: motion, speech recognition and video. Do not use it to check a component that you declared yourself.

## 5. Checks before submission

- [ ] It starts on a computer with no network, or it clearly states what is missing
- [ ] No registration file is left behind when the self-check fails
- [ ] It appears automatically after the Workbench restarts, and does not start after being disabled
- [ ] After the registration file is deleted, the Workbench works normally with no leftover processes
- [ ] After the Workbench is force-quit, the service exits on its own within a few seconds
- [ ] It works normally when the path contains Chinese characters and spaces
- [ ] Error messages explain how to fix the problem
- [ ] When using the GPU, running at the same time as speech recognition does not report insufficient VRAM
- [ ] With a `hyperlink` declaration: the settings page reports no mistake in it, and after a restart of the workbench the job is still found by its id
- [ ] The README states installation, disabling, uninstallation, disk usage, and license
