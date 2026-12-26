# Ruyi ASR 0.2.5 · Windows x64

[中文](README.md) · **English**

Prepare on an internet-connected Windows x64 machine. AMD graphics cards and no graphics card are both fine. The target machine may be offline. Prefer available NVIDIA CUDA, and use the CPU when necessary. We recommend reserving 18 GB on the preparation machine and 9 GB on the offline machine. Use an NTFS or exFAT removable drive.

1. Extract to a short local path and double-click `Prepare.cmd`. The first download is about 5 GB. Wait until READY appears, then copy the entire `RuyiASR` folder. No need to transfer tools, login credentials, caches, or the development machine's Python. To prepare and register directly on the internet-connected machine, double-click `Install.cmd`.
2. On the offline machine, place `RuyiASR` in a fixed location, then double-click `Register.cmd`. If a prompt says that a runtime is missing, first run `VC_redist.x64.exe` in the folder. Install a compatible NVIDIA driver for CUDA 12.8 yourself. Reopen the workbench and select local Qwen3-ASR in voice settings.
3. `Check.cmd` checks the model SHA-256, dependencies, and processor offline. After moving, register again at the new location. `Unregister.cmd` removes this registration and keeps the local files. Multiple installations share the same component ID; registration replaces the current user's old ASR registration.

The public ZIP contains only the bootstrapper, pinned dependency manifest, and source code. Preparation fetches runtimes and weights from Python/uv, PyPI, PyTorch, Microsoft, and the [Qwen official repository](https://huggingface.co/Qwen/Qwen3-ASR-0.6B-hf). For versions and weight digests, see requirements-win.txt and model.json. No Hugging Face account is needed. Python, uv, PyTorch, Qwen, and each dependency remain under their respective licenses.

If you have already prepared the same torch-2.9.1+cu128-cp311-cp311-win_amd64.whl through Motion Engine, you can point `RUYI_TORCH_WHEEL` to that file. Its pinned SHA-256 is verified before installation. Internal automation can call `Prepare.cmd unattended` and `RuyiASR\Register.cmd unattended`.

Shares the local GPU queue with the new Motion Engine. ASR loads on the first request and unloads after 600 seconds idle. Queued motion tasks can make an idle ASR release the model early. By default it waits 10 seconds for the GPU. It can use the CPU when VRAM is insufficient, the queue wait times out, or no GPU is available. To release manually, use the service's existing `POST /v1/unload`. The local service listens only on 127.0.0.1, and audio is not stored with task records.
