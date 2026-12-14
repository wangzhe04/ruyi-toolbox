# 参考动作与 Blender 工程

可选的单人动作处理组件。按任务启动，任务结束即退出。运行时使用本地 MediaPipe、OpenCV、Blender 4.5 的 bpy 和 FFmpeg。CPU 可以运行，无需另装 Blender 桌面版或 CUDA。安装过程需要下载较大的二进制包，请预留数 GB 空间。

## Windows 安装

在 ruyi-toolbox 根目录用 PowerShell 执行，需先安装 uv。脚本在组件目录建立 Python 3.11 的独立环境，完成自检后登记。省略 `-Register` 可以只安装和自检。

```powershell
.\motion-reference\scripts\install.ps1 -Register
```

登记在 `~/.ruyi-toolbox/components/motion-reference.json`，也支持 `RUYI_TOOLBOX_HOME`。如意版本需要识别 `worker` 类型。重新打开工作台，在设置的扩展组件里确认已启用。更换安装路径后重新登记。停用可通过工作台开关，取消登记可执行以下命令。

```powershell
.\motion-reference\.venv\Scripts\python.exe -I -m ruyi_motion_reference unregister
```

## 使用

让 Agent 调用 `motion_build`，把结果写入新的工作区子目录。输入为单人全身 MP4、WebM、Kimodo 原始 NPZ 或上次生成的 motion.json。相机固定、手脚无遮挡效果较好。多人物、明显剪辑、镜头移动、手指、面部和转身遮挡不适合本组件。姿态模型可能误认主体或左右侧，请看对比视频确认。

```json
{"path":"refs/wave.mp4","dest":"motions/wave-01","description":"左手挥动两次","fps":24,"start":0,"seconds":4,"step":6,"passes":2,"rig":"reference","focusSeconds":0.5}
```

- `animation.blend` 包含可编辑的分段人形、15 根骨骼、材质灯光、正交相机、Action、时间标记和视频序列编辑器里的相对路径对比片。渲染使用 3D 场景。时间轴与视频按同一帧率推进，打开时停在选定帧。
- `review.mp4` 为 768×384 的无声双画面 H.264。左侧为对齐的输入或骨骼，右侧为 Cycles 渲染。移动时请把四个文件放在同一个目录。
- `motion.json` 保存归一化到躯干长度 0.52 的三维轨迹，Z 向上，X 向右。单目深度只作估计。骨长固定，四元数插值，源动作可供换比例重算。
- `report.json` 记录每帧的源时间、误差最大的关节、目标减投影的屏幕偏移（向右、向下为正）、低置信度关节、轮廓 IoU 和汇总。重新使用轨迹时，轮廓参照为骨架线条。与视频分割 IoU 不可直接比较。

视频解码按标称帧率定位，变帧率视频可能漂移。最多 240 帧。长时间遮挡、主体置信度不足、输入异常会中断。渲染和输入数据先放在工作台建立的临时目录。组件不执行输入脚本，也不打开来历不明的 .blend 文件。把原始视频和人物动作当作敏感素材管理。

## 给已有角色套动作

在 Blender 4.5 的偏好设置中从磁盘安装 [blender_import.py](blender_import.py) 并启用，或者在文本编辑器中运行此脚本一次。在工程副本中选择本地 FK 骨架对象，切到对象模式，使用 File → Import → Ruyi Motion 选择 `motion.json`。插件按肩线和腿长估计朝向与尺度，逐帧烘焙到新 Action，并更新场景帧率及区间。导入的是提取的轨迹，原工程中的稀疏关键帧保存在 animation.blend。

支持如意命名和简单 Mixamo FK 命名，允许 `mixamorig:` 前缀。请使用静止姿势、无 Action、无 NLA、无驱动、无约束的副本。复杂控制器、非标准继承、手指和扭转骨需要另行适配。插件只在 Blender 中读取用户手选的 JSON，不会把已有工程交给后台处理。

## 回归

```powershell
cd motion-reference
.\.venv\Scripts\python.exe -I -m unittest discover -s tests -v
```

用原创的 22 关节合成动作跑真实 Cycles、MP4 编码、视频检测、动作复用及插件导入。四种 NPZ 骨架的结构测试只使用合成数组。这里不包含 Kimodo 模型、推理代码、训练集或第三方角色。来源与格式见 [Kimodo](https://github.com/nv-tlabs/kimodo)。发布带有第三方二进制包的离线版前请单独核对各项许可。
