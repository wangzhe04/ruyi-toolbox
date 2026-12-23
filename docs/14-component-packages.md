# 14 · 组件包与组件管理器

写给做组件的人。用户看的说明在 [manager/README.md](../manager/README.md)。
登记文件本身的规则不变，见[组件登记约定](00-component-registry.md)；HyperLink 声明以工作台仓库的[《把你的组件接进 HyperLink》](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)为准。

## 1. 一个包里有什么

一个 `.ruyi.zip`，或解开后同样形状的文件夹：

```text
component.json     清单
files.json         每个文件的 [字节数, SHA-256]
start.py           入口，由打包工具生成
app/               组件自己的代码
lib/               依赖，直接解开的轮子
licences/          许可原文
models/<编号>/      可选。只有自己搬到离线电脑用的包才带
```

组件跑在管理器自带的 Python 上，与电脑上装的任何 Python 无关，`PYTHONPATH` 之类的环境变量也影响不到它。

## 2. 清单

`component.json` 由组件文件夹里的 `package.json` 生成。现成的例子：[asr-stream/package.json](../asr-stream/package.json)、[asr-shim/package.json](../asr-shim/package.json)。

| 字段 | 写什么 |
|---|---|
| `id` `version` `kind` `name` `nameEn` | 与登记文件相同。版本写成 `1.2.3` |
| `python` | 完整的版本，例如 `3.12.10`。不同版本并存，不互相替换 |
| `needs.workbench` | 需要的最低工作台版本 |
| `needs.contract` | 能用的连接约定版本 `[最低, 最高]`，现在写 `[1, 1]` |
| `hardware` | `gpu`：`none`、`optional` 或 `required`；`memoryMiB`：运行时大约要多少内存 |
| `storesText` | 会不会把用户的文字存在磁盘上。必须写明 `true` 或 `false` |
| `licences` | 见第 3 节 |
| `models` | 每份模型的编号、名字、文件（字节数和 SHA-256）和下载地址。`optional: true` 表示没有它也能用 |
| `adopt` | 显卡运行库太大、不放进包里时，写明要从用户原来的安装里沿用哪些库、最低版本 |
| `register` | 怎样登记：`module`、`env`，以及 `service` `provides` 或 `mcp` `hyperlink` |
| `doctor` | 组件自己的体检命令的参数，退出码 0 算通过 |

`sizeMiB` 由打包工具填写。只在 `package.json` 里用、不进清单的有 `app`（要打包的代码文件夹）和 `drop`（不要的文件）。

`register` 里可以用这些占位：`{home}` 程序所在的版本文件夹，`{work}` 组件的作品文件夹，`{models}` 模型总目录，`{model:编号}` 某一份模型。
提到没有装的可选模型时，那一项会自动略去；列表里的一项也可以用 `"when": "模型编号"` 写明条件。

## 3. 许可：少一项就不出包

`licences` 的每一项写明 `part`（`code` 自己的代码、`library` 运行库、`embedded` 内嵌的库、`weights` 模型）、`name`、`licence`、`source`，除模型外还要有许可原文 `text` 和它管哪些文件 `files`。

打包工具会核对：

- 包里每个文件都归在某一项名下。
- 每个 `.dll` 和 `.exe` 都被点到文件名，不能只靠 `**` 盖过去。内嵌的库最容易漏。
- 许可原文真的在。
- 没有 GPL、AGPL、禁止商用或写着「未知」的许可。GCC 运行库带着明确的例外，可以。
- 清单里没有多写包里不存在的文件。

模型权重缺省不进包，由用户从原站下载；我们只固定版本和摘要。

## 4. 打包

```powershell
python manager\pack.py asr-stream --out dist
python manager\build.py --packages dist --out dist
```

第一条做出组件包。依赖按 `requirements-win.txt` 里的摘要从 PyPI 取，对不上就停。第二条把管理器、它的 Python 和组件包做成一个给用户双击的压缩包。
同样的输入会得到逐字节相同的包。

`--with-models <文件夹>` 会把模型也装进去，适合自己搬到不能联网的电脑，不要公开发布。

## 5. 安装时发生什么

| 步骤 | 中途断电的结果 |
|---|---|
| 核对清单、连接约定、磁盘空间、路径长度 | 没有改动 |
| 准备共用的 Python 和模型。本机已有一模一样的模型就直接沿用 | 旧版本照常可用 |
| 解压到临时位置，逐个核对 SHA-256 | 同上 |
| 改名为版本文件夹，在最终位置体检，并照如意的办法启动一次 | 同上，没体检完的版本下次会清掉 |
| 替换登记文件。这是唯一起作用的一步 | 要么是旧版，要么是新版 |
| 清掉更旧的版本，留下上一版 | 新版可用，下次接着清 |

体检没有通过，就删掉新版本，登记不变。

位置：

```text
%LOCALAPPDATA%\RuyiToolbox\
  python\3.12.10\                 各组件共用
  models\<编号>\                   可以由几个组件共用
  components\<组件>\<版本>\         程序。修复时文件夹叫 <版本>~2
  work\<组件>\                     用户的作品，卸载时默认不动
  组件管理器.cmd
```

`%USERPROFILE%\.ruyi-toolbox\components\<组件>.json` 仍是唯一的登记。管理器写的登记多出 `needs`、`hardware`、`sizeMiB`、`storesText`、`licences` 和 `managedBy`，旧版工作台会忽略它们。

## 6. 三种卸载

| 方式 | 登记 | 程序和没有别人用的模型 | 作品 |
|---|---|---|---|
| `registration` 停用 | 撤掉 | 留着，「回退」可以恢复 | 留着 |
| `program` 删除程序 | 撤掉 | 删除 | 留着 |
| `all` 连作品一起 | 撤掉 | 删除 | 放进回收站；放不进去就不删 |

管理器来之前、用脚本装的那一份，管理器从不删它的文件。

## 7. 命令

双击「组件管理器.cmd」走菜单。带参数时是命令：

```text
组件管理器.cmd list [--json]
组件管理器.cmd install <包> [--online] [--older]
组件管理器.cmd update [组件] [--online]
组件管理器.cmd doctor [组件] [--deep] [--json]
组件管理器.cmd rollback <组件>
组件管理器.cmd uninstall <组件> --level registration|program|all [--yes]
组件管理器.cmd clean
```

不加 `--online` 就不联网。`doctor --json` 的格式是 `ruyi.toolbox.doctor.v1`：每项检查有 `name`、`status`（`passed`、`failed`、`skipped`）、不随文字改变的 `code` 和一句说明。里面没有用户内容，用户目录写成 `~`。

## 8. 还没有做的

- 在线查找新版本。现在把新的组件包放进 `packages` 文件夹，再选「安装或更新」。
- 全新安装显卡版语音识别。显卡运行库有好几 GB，管理器目前只接管已经装好的那一份。
- 工作台里的显示和「需要先更新哪一个」的提示，由工作台一侧读取登记里的 `needs` 来做。
