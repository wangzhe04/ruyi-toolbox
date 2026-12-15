# 在本机编辑器工程中导入动作

Ruyi HyperLink 先核对工程版本和原动作文件，再通过本机编辑器新建一个原生资产。引擎保存后退出，再启动独立进程打开资产，抽查首帧、中间帧和末帧。可以重新查询这份回读记录，并核对当前磁盘文件有没有变化。

| 目标 | 需要的本机软件和源文件 | 新增内容 | 回读范围 |
|---|---|---|---|
| Unreal Engine 5 | 已安装 UE5.5，可信工程启用 Python Editor Script Plugin 和 Editor Scripting Utilities，工程内有 Manny/Quinn 兼容网格。拼接时启用 `unreal` | `/Game/RuyiMotion/Ruyi_<id>` 下对应命名的 AnimSequence，沿用目标 Skeleton | 校验骨架、动画轨、帧数与时长。比对保存前后根骨、骨盆、头、双手、双脚的世界位置，单轴误差上限 0.1 厘米 |
| Godot 4 | 已安装 Godot 4，工程有 `project.godot`。拼接时启用 `blender` 以生成骨架信息 | `res://RuyiMotion/Ruyi_<id>.tscn`，内含原骨架 Skeleton3D 和 AnimationPlayer，动作名 RuyiMotion | 检查旋转轨、根平移轨和键数，抽样比对全部关节与原动作的世界位置，误差上限 1 毫米 |
| Blender | Motion Engine 随附 bpy 4.5，使用相容的 `.blend` 工程。拼接时启用 `blender` | 原工程旁 `RuyiMotion/Ruyi_<id>.blend` 副本，当前场景追加原骨架及可编辑动作，设为 30 fps 和该动作的帧范围 | 检查动作时间和骨骼数，抽样比对所有骨头与原动作的位置，单轴误差上限 0.2 毫米 |

UE 和 Godot 编辑器需自行预装。离线机无需联网下载脚本。授权和工作目录存放在本机，搬运模型时请勿搬运 `editor-projects` 和其他机器的授权。工程入口、引擎二进制和目标网格必须是可访问的本机文件，目标目录不使用符号链接或目录联接。

## 1. 在离线机授权可信的测试工程

关闭要导入的编辑器工程，在 Motion Engine 安装目录运行下面的 PowerShell 命令。可根据实际软件选择其中一项。请先使用测试副本。打开工程可能执行项目自带的插件、初始化脚本或自动加载项，只应授权自己信任的项目和编辑器。

```powershell
$python = ".\runtime\python.exe"
& $python -I -X utf8 motion_editor.py grant anim blender "D:\Show\Shot.blend" --trust-and-write
& $python -I -X utf8 motion_editor.py grant game godot "D:\Game\project.godot" --editor "D:\Godot\Godot_v4.7.2-stable_win64_console.exe" --trust-and-write
& $python -I -X utf8 motion_editor.py grant ue5 ue "D:\MyGame\MyGame.uproject" --editor "D:\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" --mesh "/Game/Characters/Mannequins/Meshes/SKM_Manny" --trust-and-write
& $python -I -X utf8 motion_editor.py list
```

省略 `--trust-and-write` 仅允许读取已授权的工程概要，不会启动编辑器。授权别名使用小写字母开头，最多 32 个小写英文字母、数字、下划线或连字符。授权留在本安装下的所有 MCP 会话中。Agent 无法通过这两个 MCP 工具创建授权或传入程序、脚本、工程路径。工作台仍按执行权限管控导入。

需要更换工程、调整写权限或升级编辑器时，先撤销旧授权，再按上面的步骤重新授权。

```powershell
& $python -I -X utf8 motion_editor.py revoke game
```

撤销不删除原工程和已有资产，之后不能再通过该别名核验其交付。授权文件和编辑器均须置于信任的本机账户下。此机制无法隔离有本机写权限的软件。

## 2. 在如意中使用

> 把刚才确认的完整动作拼接成片导入 game 工程。先核对工程版本和主文件，再创建一个新的原生动画。结束后检查真实回读结果，记录抽查帧和生成的资产名。

1. 运行 `motion_compose`，可以只提供一个原动作片段。等待 `kimodo_status` 返回 `done`，确认主文件为 `jobs/<源作业ID>/motion.npz` 和它的 SHA-256。默认生成 UE 人形包及 Blender 全骨架。G1 不支持 UE。
2. `motion_editor_inspect {}` 列出可用别名。`motion_editor_inspect {"project":"game"}` 读取当前工程入口和导入目录的版本、目标、写权限、最近 16 个资产名称和大小。版本覆盖授权、工程入口内容、UE 网格内容及工具输出目录里相关资产的名称、大小和修改时间。它不跟踪编辑器中未保存的操作。
3. 调用 `motion_editor_import`，把下方占位符换成实际值。编辑会新建资产，保留原件。请为每次独立导入生成一个 32 位小写十六进制的请求键。重试同一请求时复用原键及所有原参数。
4. 用 `kimodo_status` 和返回的导入作业 ID 查询。只有回读通过时才会得到 `rlink.editor.reloaded=true` 和 `editor_asset_reload=passed`。再次查询状态或调用 `motion_editor_inspect {"project":"game","asset":"Ruyi_<导入作业ID>"}` 会重新核对目标磁盘文件的 SHA-256。读取既有报告不会再次启动编辑器。
5. 报错、取消或断开连接可能发生在资产保存之后。先检查原作业和新资产。若文件已生成而回读失败，它仍可能出现在 `recent` 中。该列表是磁盘清单，验收需看 `verifiedAsset` 或成功回执。不要直接重复提交。

```json
{
  "project": "game",
  "expectedRevision": "<工程 revision>",
  "source": "jobs/<源作业ID>/motion.npz",
  "expectedSources": {
    "jobs/<源作业ID>/motion.npz": "<主文件 SHA-256>"
  },
  "idempotencyKey": "<请求键>"
}
```

## 3. 验证

安装目录的命令会实际执行 MCP 提交、回读、校验和重复请求测试。每个别名新建一个资产，请使用已授权的临时工程。

```powershell
& $python -I -X utf8 verify_editors.py <源作业ID> anim game ue5
```

工作台仓库的联调命令另测权限、缺失授权、错误版本和回执存储。请将占位符替换为**测试注册目录**和该安装里的实际 ID。

```powershell
node dev-harness/ruyi-hyperlink-editors.e2e.js <测试注册目录> <源作业ID> anim game ue5
```

本机测试覆盖 UE5.5 的 Manny、Quinn，Godot 4.5.1、4.7.2 及 bpy 4.5.3。回读确认原生骨骼、时间与抽样姿态。Godot 和 Blender 输出保留导入骨架，不自动替换现有角色。蒙皮、碰撞、足部接触质量、游戏运行时行为和艺术观感仍需在目标项目里检查。
