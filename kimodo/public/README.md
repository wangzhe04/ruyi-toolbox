# 如意动作工作室 · Kimodo 1.0.0

适用于 Windows 10/11 x64、支持 AVX 的处理器、32 GB 以上内存和 NVIDIA 显卡。建议使用支持 CUDA 12.8 的驱动。请先阅读 [使用许可](RuyiMotion/NOTICE.md)。公开压缩包不含权重。首次准备需要访问 GitHub、PyPI、PyTorch、Microsoft 和 Hugging Face，预计下载约 32 GB。请在 NTFS 或 exFAT 磁盘上预留 60 GB 以上空间，目标机预留 45 GB 以上。

## 给断网电脑安装

1. 在联网 Windows 电脑上把 ZIP 完整解压到短路径，例如 `D:\RM`。双击 **Prepare.cmd**。它在当前目录准备独立 Python、CUDA 版 PyTorch、本地文本编码器、8 个动作模型、评分模型、Blender 和视频工具，校验模型文件并自检。看到 READY 后再复制。准备过程不在这台电脑登记插件。
2. 只需把整个 **RuyiMotion** 子目录复制到断网电脑，例如 `D:\RuyiMotion`。保留目录结构。双击其中的 **Register.cmd** 完成检查和登记，重启如意工作台，启用 Kimodo。若目标机提示缺少 MSVCP140 等运行库，先运行目录内的微软 VC_redist.x64.exe，再登记。
3. 双击 **Editor.cmd** 可以独立打开本机时间轴。其余功能、示例和卸载方法见 [操作手册](RuyiMotion/README.md)。工作台、Agent 对话服务和显卡驱动需自行部署。包内的 Llama 3 只用于动作文本编码。

如果只想装在当前联网电脑，直接双击 **Install.cmd**，它会依次执行准备和登记。断点续传或修复时，关闭正在使用本目录的程序，在原目录重跑。请勿合并多个版本的文件夹。遇到网络错误请确认上列站点可达，必要时配置 HTTPS_PROXY 或 UV_DEFAULT_INDEX。准备成功后可仅保留 RuyiMotion 目录。

## 已获授权的 SMPL-X 用户

默认安装无需登录。若要增加第 9 个动作模型，先按 [NVIDIA 模型卡](https://huggingface.co/nvidia/Kimodo-SMPLX-RP-v1) 单独获得授权，在 Prepare.cmd 旁新建 gated 目录，把下述版本的快照直接放进去，保留 stats 等子目录。使用已登录的 Hugging Face CLI 时可在解压目录执行

```powershell
hf download nvidia/Kimodo-SMPLX-RP-v1 --revision 1419ba56b734c48bbafb41fefa84088ca94583b5 --local-dir gated
```

再运行 Prepare.cmd。只会导入清单中哈希匹配的模型文件。不要把令牌或登录文件复制进去。请遵守非商业内部科研许可，勿分发生成的目录。SMPL-X 网格需另行授权。

## 上游组件

本发行包包含预编译的 Kimodo、MotionCorrection、Viser、SOMA-X、如意参考动作组件及 uv。许可证见 RuyiMotion/notices。MotionCorrection 使用 [Eigen 3.4.0 源码](https://gitlab.com/libeigen/eigen/-/tree/3.4.0) 和 [pybind11 v2.11.1](https://github.com/pybind/pybind11/tree/v2.11.1)。组件版本和构建步骤见仓库 kimodo/BUILD.md。
