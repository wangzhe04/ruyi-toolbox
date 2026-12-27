"""一张编出来的显卡，几个进程一起用：谁占了多少，各写一个文件。不需要 torch、显卡和模型。

直接运行就是一个进程，和测试里的听写抢同一张卡：
    python invented_card.py motion <队伍文件所在的文件夹> <次数> <每次几秒> <隔几秒>
    python invented_card.py speech <某一版 asr-shim 的文件夹> <几句话> <隔几秒>
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time
import types

MIB = 1024 * 1024
CONTEXT = 171   # 空的 CUDA 环境也占这么多
WEIGHTS, PEAK = 1500, 1900   # 0.6B：装好时，算过一句以后


class Card:
    def __init__(self, folder, total=None, others=None):
        self.folder = Path(folder)
        if total is not None:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.write("card", total)
            self.write("others", others or 0)

    def write(self, name, mib):
        draft = self.folder / ("%s.%d.part" % (name, os.getpid()))
        draft.write_text(str(mib))
        for _ in range(200):
            try:
                return draft.replace(self.folder / name)
            except PermissionError:   # 别的进程正开着它
                time.sleep(.002)
        raise RuntimeError("could not write " + name)

    def read(self, name):
        for _ in range(200):
            try:
                return int((self.folder / name).read_text())
            except FileNotFoundError:
                return 0
            except (PermissionError, ValueError):
                time.sleep(.002)
        raise RuntimeError("could not read " + name)

    @property
    def total(self):
        return self.read("card")

    def free(self):
        return self.total - self.read("others") - sum(self.read(p.name) for p in self.folder.glob("*.held"))

    def take(self, who, mib):
        self.write(who + ".held", mib)
        with open(self.folder / "lowest.txt", "a") as out:
            out.write("%d\n" % self.free())

    def lowest(self):
        log = self.folder / "lowest.txt"
        return min(map(int, log.read_text().split())) if log.exists() else self.free()


def fake_torch(card, who, *, hip=None):
    """只够 asr-shim 装载用的 torch，显存来自编出来的那张卡。"""
    held = who + ".held"
    cuda = types.SimpleNamespace(
        is_available=lambda: True, device_count=lambda: 1, get_device_name=lambda n: "Invented", is_bf16_supported=lambda: True,
        mem_get_info=lambda: (max(0, card.free()) * MIB, card.total * MIB), synchronize=lambda: None, ipc_collect=lambda: None,
        memory_reserved=lambda: max(0, card.read(held) - CONTEXT) * MIB, empty_cache=lambda: None)
    torch = types.ModuleType("torch")
    torch.cuda, torch.version = cuda, types.SimpleNamespace(hip=hip, cuda=None if hip else "12.8")
    torch.bfloat16, torch.float16, torch.float32 = "bfloat16", "float16", "float32"
    torch.zeros = lambda *a, **k: object()
    return torch


def fake_transformers(card, who, load_sec=.05):
    class Model:
        def to(self, device):
            if device == "cuda":
                time.sleep(load_sec)
                card.take(who, CONTEXT + WEIGHTS)
            return self

        def eval(self):
            return self

        def float(self):
            return self

    module = types.ModuleType("transformers")
    module.AutoProcessor = types.SimpleNamespace(from_pretrained=lambda *a, **k: object())
    module.AutoModelForMultimodalLM = types.SimpleNamespace(from_pretrained=lambda *a, **k: Model())
    return module


def speech_backend(module, card, who="speech", sentence=.02, **options):
    """某一版的 Qwen3AsrBackend，只换掉真正计算的那一步。module 是那一版的 qwen_backend。"""
    class Invented(module.Qwen3AsrBackend):
        def _transcribe_one(self, samples, language, prompt):
            if self._choice.device == "cuda":
                card.take(who, CONTEXT + PEAK)
            time.sleep(sentence)
            return "好", "Chinese"

        def _unload(self):
            super()._unload()
            if card.read(who + ".held"):
                card.take(who, CONTEXT)

    return Invented(**{**dict(model_repo="Qwen/Qwen3-ASR-0.6B-hf", model_dir=str(card.folder)), **options})


def motion_job(compute, card, seconds, need=2048, who="motion", wait=20):
    """一次动作任务，规矩和已经发布的动作引擎一样：先领票，再看显存够不够，算完还掉。回 (等了几毫秒, 显存够不够)。"""
    ticket = compute.Lease("motion").acquire(wait)
    try:
        card.take(who, CONTEXT)   # torch 一打开显卡就先占这么多，核对的时候已经算在里面了
        room = compute.preflight(fake_torch(card, who), need)
        if room["fits"]:
            card.take(who, need)
            time.sleep(seconds)
        return ticket.wait_ms, bool(room["fits"])
    finally:
        card.take(who, 0)
        ticket.release()


def _main(kind, source, count, *seconds):
    sys.path.insert(0, source)
    card = Card(os.environ["RUYI_INVENTED_CARD"])
    if kind == "motion":
        import ruyi_compute
        ruyi_compute.card_free_mib = card.free   # 不许读到这台电脑真的显卡；老版本没有这个函数，写了也没人叫
        busy, gap = map(float, seconds)
        rows = []
        for _ in range(int(count)):
            rows.append(motion_job(ruyi_compute, card, busy))
            time.sleep(gap)
        print(json.dumps(rows), flush=True)
        return
    sys.modules.update(torch=fake_torch(card, "old"), transformers=fake_transformers(card, "old"))
    import numpy as np
    from ruyi_asr_shim import qwen_backend
    from ruyi_asr_shim.audio import AudioBuffer
    from ruyi_asr_shim.engine import EngineManager
    manager = EngineManager(lambda: speech_backend(qwen_backend, card, "old"), idle_unload_sec=0)
    waits = []
    for _ in range(int(count)):
        start = time.monotonic()
        manager.transcribe(AudioBuffer(np.zeros(8000, np.float32), 16000))
        waits.append((round(1000 * (time.monotonic() - start)), manager.status()["computeReport"].get("fallback")))
        time.sleep(float(seconds[0]))
    print(json.dumps(dict(loads=manager.load_count, waits=waits)), flush=True)
    manager.shutdown()


if __name__ == "__main__":
    _main(*sys.argv[1:])
