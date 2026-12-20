# 12 · 组件接入指南

**中文** · [English](12-hyperlink-component-guide_EN.md)

本文写给想让自己的程序原生接入如意工作台的人。字段的完整定义在[组件登记约定](00-component-registry.md)、[HyperLink 协议](10-ruyi-hyperlink.md)和 [GPU 排队](11-ruyi-compute.md)，本文只讲先后顺序和容易出错的地方。

接入分四级。每一级都可以单独停下来使用。

| 级别 | 得到什么 | 需要改工作台吗 |
|---|---|---|
| 1 登记 | 自动发现、启动、停用、随工作台退出 | 不需要 |
| 2 能长时间运行 | 排队、查询进度、取消，断线后找回结果 | 不需要 |
| 3 GPU 排队 | 与语音识别、动作引擎轮流使用显卡 | 不需要，但新角色要改共用文件 |
| 4 结果回执 | 产物进入项目历史，可比较、选择、放上时间轴 | 已支持的三类不需要，新类型需要 |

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
        "registeredAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
    }
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = FOLDER / f".{COMPONENT}.{os.getpid()}.tmp"
    draft.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(draft, FOLDER / f"{COMPONENT}.json")


def unregister():
    (FOLDER / f"{COMPONENT}.json").unlink(missing_ok=True)
```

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

一次调用超过几十秒时，不要让模型一直等。推荐做法：

1. 提交后马上返回 `id` 和 `state: "queued"`。
2. 提供查询工具，返回 `queued`、`running`、`done`、`failed`、`cancelled` 之一，以及排在前面的任务数。
3. 提供取消工具。取消一个已经结束的任务时，说明没有需要取消的内容。
4. 接受可选的 `idempotencyKey`。同一个键加同样的参数返回原任务，参数不同就拒绝。断线重试才不会做两遍。
5. 出错时写清楚哪里错、怎样改。模型会照着错误信息重试。

文件留在组件自己的目录，返回相对路径。覆盖已有文件前先说明。

## 3. GPU 排队

使用显卡的组件复制 [`asr-shim/ruyi_asr_shim/ruyi_compute.py`](../asr-shim/ruyi_asr_shim/ruyi_compute.py)。它只用 Python 标准库。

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

角色目前只有 `motion`、`asr` 和 `editor`。其他名字会被 `Lease` 拒绝；只在自己的副本里加名字也不行，因为别的组件会看不见你的票。需要新角色时请提交 issue，把名字加进所有组件的同一份文件。

## 4. 结果回执

回执是返回值里的 `rlink` 对象，说明「这个结果由什么做出来、检查过什么」。语音识别的回执长这样：

```json
{
  "rlink": {
    "schema": "ruyi.hyperlink.v1",
    "profile": "asr",
    "sources":   [{ "type": "audio",      "role": "source", "sha256": "…64 位…", "bytes": 64044 }],
    "artifacts": [{ "type": "transcript", "role": "master", "sha256": "…64 位…", "bytes": 27 }],
    "timeline": {
      "unit": "ms", "precision": "chunk", "durationMs": 2000,
      "segments": [{ "startMs": 0, "endMs": 2000, "startByte": 0, "endByte": 27 }]
    },
    "checks": [
      { "name": "chunk_coverage", "status": "passed" },
      { "name": "word_alignment", "status": "not_checked" }
    ]
  }
}
```

几条原则：

- **只写做过的检查。** 没检查就写 `not_checked`，不要写成通过。
- 摘要按真实文件的字节计算。工作台会再核对一次。
- 时间区间从 0 开始，右端不含，并写明精度。
- 回执不放提示词、转写正文、密钥和本机完整路径。
- 回执不是权限。写文件、导入工程仍然要经过用户授权。
- 对方没有声明支持时，保持原来的返回内容。语音识别用请求头 `X-Ruyi-HyperLink: 1` 协商。

参考实现：[`asr-shim/ruyi_asr_shim/hyperlink.py`](../asr-shim/ruyi_asr_shim/hyperlink.py)，不到 90 行。

### 增加一个新类型

工作台目前只核对三类已登记组件的回执：动作引擎、`asr-shim` 和 `motion-reference`。其他组件返回的 `rlink` 不会进入项目历史，工具本身照常可用。增加新类型要改三处：

1. **协议**：在 [`ruyi-hyperlink-v1.schema.json`](ruyi-hyperlink-v1.schema.json) 增加 `profile`，写明来源、产物和检查项，并更新[协议说明](10-ruyi-hyperlink.md)。只增加可选内容，不改已有字段。
2. **组件**：返回回执，附上正常、失败和旧客户端三种情况的测试。
3. **工作台**：在 [ruyi-workbench-oss](https://github.com/wangzhe04/ruyi-workbench-oss) 的 `ruyi-workbench/app/src/04k-hyperlink.js` 登记这个类型，说明凭什么确认回执来自这个组件，并补 `dev-harness/ruyi-hyperlink.e2e.js`。

先在任一仓库提 issue 说明用途和产物，再动手写代码，可以少走弯路。

## 5. 提交前检查

- [ ] 在没有网络的电脑上能启动，或者明确说明缺什么
- [ ] 自检不通过时不会留下登记文件
- [ ] 重启工作台后自动出现，停用后不再启动
- [ ] 删除登记文件后工作台正常，没有遗留进程
- [ ] 强制结束工作台后，服务在几秒内自己退出
- [ ] 路径里有中文和空格时正常
- [ ] 出错信息说明了怎样改
- [ ] 使用显卡时，和语音识别同时运行不会报显存不足
- [ ] README 写明安装、停用、卸载、占用空间和许可证
