# 本地使用说明与第三方许可

本离线包仅供已取得相应许可的用户在其自有设备上使用。请勿上传、共享或随代码仓库分发。运行前请阅读权重目录中的 LICENSE、README.md、USE_POLICY.md 和 notices 下的声明。

- [Kimodo](https://github.com/nv-tlabs/kimodo/tree/e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954) 代码版权归 NVIDIA 及贡献者，Apache-2.0。Windows 版适配了文本适配器加载顺序和多段进度回调，改动见 prepare_runtime.py。随附其指定的 [Viser 分支](https://github.com/nv-tlabs/kimodo-viser) 和 [SOMA-X](https://github.com/NVlabs/SOMA-X)。各依赖的许可随包保留。
- SOMA、G1 和 TMR 的模型说明见各快照及 [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/)。
- **Kimodo-SMPLX-RP-v1 仅限已获授权的非商用内部科学研究与开发。** [模型卡](https://huggingface.co/nvidia/Kimodo-SMPLX-RP-v1) 指定 [NVIDIA Internal Scientific Research and Development Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-internal-scientific-research-and-development-model-license/)，限制分发和生产使用。仓库随附 LICENSE 文本与模型卡存在差异，请遵守获批时的条款。SMPL-X 人体网格另行授权。
- **Built with Meta Llama 3**. Meta Llama 3 is licensed under the Meta Llama 3 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved. 模型目录内含许可和可接受使用政策。使用 McGill-NLP 的两层 LLM2Vec 适配器。基础权重通过公开镜像取得，四个分片均按 Meta 发布的 SHA-256 校验。
- Blender bpy、FFmpeg、MediaPipe、OpenCV、PyTorch CUDA、Python、Microsoft VC 运行库等分别遵循原许可。包内的第三方二进制、模型与样例不采用本仓代码许可。用于发布的版本需要另行清点再分发权和源码提供义务。
- 不含 BONES-SEED 数据集或完整评测样本。导入外部模型、动作和视频前请确认具有使用权。编辑器能读写本机文件，请仅在可信本地环境使用，只加载可信素材。
