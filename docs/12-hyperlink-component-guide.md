# 12 · 组件接入指南

**中文** · [English](12-hyperlink-component-guide_EN.md)

本文写给想让自己的程序原生接入如意工作台的人。

**HyperLink 声明和交付单以工作台仓库的[《把你的组件接进 HyperLink》](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)为唯一依据**，这里不再另写一份。
本文只讲工具箱这一侧的事：怎样登记、服务要守什么、怎样共用显卡、提交前检查什么。登记文件的完整字段见[组件登记约定](00-component-registry.md)。

> 工作台 3.1 起，增加一种新组件**不用改工作台代码**：在登记文件里写一段 `hyperlink` 声明就行。旧版工作台会忽略这一段，组件照常当普通 MCP 用。

接入分四级。每一级都可以单独停下来使用，四级都不用改工作台。

| 级别 | 得到什么 | 怎么做 |
|---|---|---|
| 1 登记 | 自动发现、启动、停用、随工作台退出 | 本文第 1 节 |
| 2 等待和续查 | 提交后由工作台等，断线或重启后按编号找回，随时能停 | 声明 `tools`，见[工作台指南](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md) |
| 3 共用显卡 | 作业和别的组件的显卡作业错开，不同时开始 | 声明里写 `gpu`；想直接参加排队，见本文第 3 节 |
| 4 项目历史 | 产物能试听、比较、选择、放上时间轴 | 声明 `studio` 和 `files`，做完后交回 `rlink`，见[工作台指南](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md) |

第 2 至 4 级只对 `kind: "mcp"` 的组件开放。语音识别服务的回执是工作台内置的，做法见第 4 节。

## 1. 登记

### 先选类型

- **给模型调用的工具**：`kind: "mcp"`。写标准的 stdio MCP 服务。大多数新组件选这个。
- **语音识别**：`kind: "service"`，在 `provides` 里写 `asr` 或 `asr-stream`。
- `kind: "worker"` 只供 `motion-reference` 使用，其他组件会被忽略。

工作台会跳过它不认识的能力类型，所以写 `tts` 这类新类型不会报错，也不会生效。

### 写登记文件

登记前先自检：程序能启动，依赖能导入，模型文件齐全。自检不通过就不要登记，直接说明原因。

```python
import json, os, sys, time
from pathlib import Path

COMPONENT = "my-tool"                     # 小写字母、数字和短横线，与文件名一致
HOME = Path(__file__).resolve().parent
FOLDER = Path.home() / ".ruyi-toolbox" / "components"


def register():
    row = {
        "schema": 1, "id": COMPONENT, "kind": "mcp", "name": "我的工具", "version": "0.1.0",
        "run": {"command": sys.executable, "args": ["-m", "my_tool"], "cwd": str(HOME), "env": {}},
        "mcp": {"transport": "stdio"},
        "storesText": True,               # 会不会把用户的话存在磁盘上，日志和缓存也算
        "sendsOut": False,                # 交给它的内容会不会离开这台电脑
        "needs": {"workbench": "3.1.0", "contract": [1, 1]},
        "licences": [{"part": "code", "name": COMPONENT, "licence": "Apache-2.0"}],   # 模型另写一行
        "registeredAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
    }
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = FOLDER / f".{COMPONENT}.{os.getpid()}.tmp"
    draft.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(draft, FOLDER / f"{COMPONENT}.json")


def unregister():
    (FOLDER / f"{COMPONENT}.json").unlink(missing_ok=True)
```

`storesText`、`sendsOut`、`needs`、`licences` 每个组件都要写，看过自己的代码再填，含义见[登记约定 §2.5](00-component-registry.md)。没写的按最谨慎的算。

常见错误：

- `command` 和 `cwd` 必须是存在的绝对路径。工作台不经过命令行解释器，也不展开 `%变量%`。
- 文件用不带 BOM 的 UTF-8。
- 不要在 `env` 或 `args` 里放密钥。
- 搬动目录后要重新登记，旧路径会被当作没有安装。
- `id` 只用小写字母、数字和短横线，以字母或数字开头，最多 40 个字符，并与文件名相同。
- 登记文件不超过 32 KB。工作台最多读取 20 个组件。

### 确认接上了

1. 重启工作台，打开设置里的「扩展组件」。组件应该出现在列表里，并显示状态。
2. MCP 组件：新建对话，让模型调用其中一个工具。
3. 没有出现时，在数据目录（默认 `%USERPROFILE%\.ruyi-workbench`）的 `logs` 里查找 `toolbox_component_skip`。后面的 `reason` 就是被跳过的原因，例如 `run.command-missing` 表示程序路径不存在。


### 服务类组件

除上面的公共字段外，服务还要写明端口、健康检查和提供的能力：

```json
{
  "kind": "service",
  "service": { "port": 8790, "portEnv": "RUYI_ASR_PORT", "health": "/health", "component": "ruyi-asr-shim" },
  "provides": [{ "type": "asr", "basePath": "/v1", "model": "qwen3-asr-0.6b", "protocol": "transcriptions" }]
}
```

- `port` 不小于 1024。`component` 要与健康检查返回的 `component` 一致，工作台用它确认端口上是你的程序。
- `provides` 的每一项都要有 `model`，缺了会被直接忽略，不会报错。
- 实时识别的写法和其余字段见[组件登记 2.2 节](00-component-registry.md#22-kind-service--常驻本机的小-http-服务)。

服务程序自己要做到：

- 只监听 `127.0.0.1`，拒绝带 `Origin` 头的请求和其他 `Host`。
- 端口以 `portEnv` 指定的环境变量为准。
- 健康检查立刻返回，不装载模型。
- 看住 `RUYI_TOOLBOX_PARENT_PID`，工作台不在了就自己退出。
- 启动失败时立即退出，并在 stderr 写一句说明。日志不写用户内容。

## 2. 能长时间运行

一次调用超过几十秒时，不要让模型一直等：提交后马上返回编号，再给一个查询工具和一个停止工具。
在声明里写明哪个工具提交、哪个查询、哪个停止，等待和断线后的续查就由工作台来做。

状态词、编号规则、请求键的算法和出错时的写法都在[工作台指南](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)的「工具要回什么」和「让丢了的作业找得回来」两节。
可以照着改的完整例子是工作台仓库里的 `dev-harness/lib/fake-voice-component.js`，随工作台附带的本地配音（`ruyi-workbench/components/voice`）是一个真实组件。

另外三条是工具箱自己的要求：

- 文件留在组件自己的作品目录，覆盖已有文件前先说明。
- 错误信息写清楚哪里错、怎样改。模型会照着它重试。
- 程序被强制结束后，再查同一个编号要么接着做，要么明确回答失败，不能一直显示「在做」。

## 3. GPU 排队

在声明里写 `gpu: true` 就会排队：你的作业没结束，工作台不让别的组件的显卡作业开始。不需要别的代码，也不用申请角色名。什么时候算结束、多久没有回应会让出来，见[工作台指南](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)的「和别人共用显卡」。

想让组件在工作台之外也守规矩，或者和语音识别、动作引擎同时排在一条队里，就参加 `ruyi.compute.v1`：复制 [`asr-shim/ruyi_asr_shim/ruyi_compute.py`](../asr-shim/ruyi_asr_shim/ruyi_compute.py)。它只用 Python 标准库。
参加以后还要给一个 `role: "info"` 的工具，在回答里带上 `compute`，否则工作台仍按一次一个来放行。

只写 `gpu` 管不到已经装在显存里的模型：语音识别转写完，模型缺省还会留 10 分钟，它只对 `ruyi.compute.v1` 队伍里的等待者让位。它替排队的 `motion` 和 `editor` 各留 2048 MiB，留得出就不让（见 [11 号文](11-ruyi-compute.md)）；另一个 `asr` 来排队，它总是让。显存吃紧的组件应当参加排队。

```python
from ruyi_compute import Lease, preflight

lease = Lease("asr").acquire(timeout=300, progress=print)   # 排队，超时抛 TimeoutError
try:
    import torch
    room = preflight(torch, need_mib=2200)                  # 领到票以后再看显存
    if not room["fits"]:
        raise MemoryError("显存不足，请改用 CPU")
    ...                                                     # 装载模型并计算
finally:
    lease.release()
```

- 先领票，再装载模型。先装载就失去了排队的意义。
- 空闲时检查 `lease.contended()`，有人在等就卸载模型并归还。
- 进程意外退出时系统会释放文件锁，不需要额外清理。
- 不要自己写另一种锁，也不要结束别人的进程。

参加排队的角色目前只有 `motion`、`asr` 和 `editor`。其他名字会被 `Lease` 拒绝；只在自己的副本里加名字也不行，因为别的组件会看不见你的票。需要新角色时请提交 issue，把名字加进所有组件的同一份文件。

## 4. 结果回执

回执是返回值里的 `rlink` 对象，说明「这个结果由什么做出来、检查过什么」。

- **MCP 组件**：在声明里写 `studio` 和 `files`，做完后交回 `rlink`，格式见[工作台指南](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components.md)的「工具要回什么」。
  产物类型和检查名由你自己定，不用登记，也不用改协议或工作台。
- **语音识别服务**：`asr-shim` 用请求头 `X-Ruyi-HyperLink: 1` 协商，对方没有带这个头时保持原来的返回内容。
  参考实现：[`asr-shim/ruyi_asr_shim/hyperlink.py`](../asr-shim/ruyi_asr_shim/hyperlink.py)，不到 90 行。其他服务目前没有回执，需要的话做成 MCP。

两种都要守的原则：

- **只写做过的检查。** 没检查就写 `not_checked`，不要写成通过。
- 摘要按真实文件的字节计算。工作台会再核对一次。
- 时间区间从 0 开始，右端不含，并写明精度。
- 回执不放提示词、转写正文、密钥和本机完整路径。
- 回执不是权限。写文件、导入工程仍然要经过用户授权。

[`ruyi-hyperlink-v1.schema.json`](ruyi-hyperlink-v1.schema.json) 只描述工作台内置的动作、语音识别和视频三类回执，不用来检查你自己声明的组件。

## 5. 提交前检查

- [ ] 在没有网络的电脑上能启动，或者明确说明缺什么
- [ ] 自检不通过时不会留下登记文件
- [ ] 重启工作台后自动出现，停用后不再启动
- [ ] 删除登记文件后工作台正常，没有遗留进程
- [ ] 强制结束工作台后，服务在几秒内自己退出
- [ ] 路径里有中文和空格时正常
- [ ] 出错信息说明了怎样改
- [ ] 使用显卡时，和语音识别同时运行不会报显存不足
- [ ] 写了 `hyperlink` 声明的：设置页没有提示声明有错；提交后重启工作台，还能按编号查到结果
- [ ] README 写明安装、停用、卸载、占用空间和许可证
