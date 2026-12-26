# 听写和动作同时用显卡：在真的显卡上试一次

`asr-shim` 0.2.6 起，显存放得下两个时，有动作要做也不卸载听写的模型（规矩见 [`docs/11-ruyi-compute.md`](../../docs/11-ruyi-compute.md)）。
自动测试用的是编出来的显卡。这里的 `trial.py` 用真的模型和真的显卡走一遍，大约三分钟。

**它不改动任何东西**：不占端口，不登记，排队用的文件夹是临时的，正在运行的语音服务照常工作。顶替动作引擎的那个小进程照已经发布的规矩做：领票，看一眼显存，占 2 GB，真的计算。

先关掉游戏、UE 这样占显存的程序，也先别用如意的麦克风。然后在仓库根目录里运行（一行）：

```powershell
& "<装好的 asr-shim>\.venv\Scripts\python.exe" evaluation\asr-beside\trial.py --models-root "<装好的 asr-shim>\models"
```

想用真的一句话，加 `--wav 一句话.wav`（3 到 10 秒）。只想看看脚本本身能不能跑，用 `--invented`，不需要显卡和模型。

最后一行是 `GOOD` 才算过：

| 结果里的名字 | 该是多少 |
|---|---|
| `loads` | 1。做了 8 次动作，模型只装过一次 |
| `jobs` 里的 `fits` | 全是 `true`。动作引擎的核对一次也没有说显存不够 |
| `besideMs` 比 `aloneMs` | 看看同时计算时一句话慢多少。没有定标准，这是要量的数 |
| `lowestFreeMiB` | 不低于 512 |
| `loadedBesideMs` | 有动作在算时现装模型，也出了字 |
| `withoutRoomMs` | `no_room`，大约 300 到 700 毫秒 |

没有量的：真的动作引擎同时计算时两边各慢多少，UE 开着时会不会卡。
