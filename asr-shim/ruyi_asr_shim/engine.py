"""引擎：生命周期管理（懒加载 / 串行 / 空闲卸载）＋ Qwen3-ASR 的 transformers 实现。

分两层是为了能测：
  - `EngineManager` 只管生命周期，对后端只要求三个方法（load / transcribe / unload），
    测试注入一个假后端就能把「懒加载只加载一次、两发请求串行、空闲到点卸载、异常后锁要放开」
    这些判据全部跑到，不需要 GPU、不需要下模型。
  - `Qwen3AsrBackend` 才碰 torch / transformers，import 也推迟到真要加载时才做
    （否则 `/health` 会被 import torch 拖上好几秒，而且没装 torch 的机器连服务都起不来）。
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from typing import Callable, Protocol

from .audio import TARGET_SR, AudioBuffer, UnsupportedAudioError  # noqa: F401 - 对外再导出

LOG = logging.getLogger("ruyi_asr_shim.engine")

# request_unload() 的三种回答
UNLOADED = "unloaded"        # 卸了
NOT_LOADED = "not_loaded"    # 本来就没加载
LOADING = "loading"          # 正在加载：不等它，记一笔，加载完、在途那一发转完就卸

HURRY_SEC = .3        # 问的人说了不要等显卡（X-Ruyi-No-Room）：最多等这么久
SQUEEZED_SEC = 600   # 和别人同时用着显卡、显存不够过：这么久以内不再装在旁边，领到过一次票就不算了


class EngineError(Exception):
    """后端加载或推理失败（回 500）。"""


class CallerGone(EngineError):
    """问的人已经挂断了：没有人等这段文字，不再往下算。"""


class NoRoom(EngineError):
    """显卡现在没有位置，问的人说过这种时候不要在处理器上算。没有识别，过一会儿可以再问。"""


class Squeezed(EngineError):
    """想装在正用着显卡的人旁边，没有装成。引擎接着照老规矩排队，问的人看不到它。"""


class Backend(Protocol):
    device: str

    def load(self) -> None: ...

    def transcribe(self, pcm: AudioBuffer, language: str | None, prompt: str | None) -> dict: ...

    def unload(self) -> None: ...


class EngineManager:
    """一把锁串行；第一发请求才加载；空闲到点卸载。

    第 133 波：一个进程管多份模型（0.6B／1.7B／auto）—— 同一时刻只加载【一份】。请求带 model 且与已加载的不是同一份
    → 先卸掉再加载要的那份（显存里永远最多一份）；`unload_now()` 给如意「用户切走了 → 立刻释放显存」用。
    工厂 `backend_factory(model_name)` 按名造后端；老式无参工厂照样收（测试与单模型模式）。

    加载（含首次在线下载，可能好几分钟）虽然也在串行锁里，但有自己的状态位 `_loading`：unload 与 shutdown 看到正在加载
    就不排队等那把锁 —— unload 记一笔、加载完在途那一发转完就卸；shutdown 立刻返回、加载完那一刻看到已关闭就地卸掉。
    否则如意被杀后，看门狗要等加载结束才退得掉，孤儿进程一直占着端口。
    """

    def __init__(
        self,
        backend_factory: Callable[..., Backend],
        idle_unload_sec: int = 600,
        *,
        clock: Callable[[], float] = time.monotonic,
        default_model: str = "",
    ):
        self._factory = backend_factory
        self._idle_sec = max(0, int(idle_unload_sec))
        self._clock = clock
        self._default_model = str(default_model or "")
        self._lock = threading.Lock()          # 串行闸：加载与推理共用
        self._turn = threading.Condition()     # 等 _lock 的请求先来先服务：只有排在最前面的那一个去拿
        self._line: list[object] = []
        self._state_lock = threading.Lock()    # 只保护下面这几个小字段
        self._backend: Backend | None = None
        self._last_used = clock()
        self._load_count = 0
        self._unload_count = 0
        self._device = "unknown"
        self._model = ""                        # 加载后后端报的实际那份（auto 模式下才知道挑了哪份）
        self._requested = ""                    # 这份后端是按哪个名字造的（"" / auto / qwen3-asr-0.6b …）
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._stop_wait = threading.Event()
        self._handoff_count = 0
        self._reaper: threading.Thread | None = None
        self._loading = False                   # 正在加载（_lock 由加载的那个请求拿着）
        self._arriving: Backend | None = None   # 正在加载的那一份，还没装好
        self._unload_pending = False            # 收到了 unload、还没兑现：拿着锁的那一发转完就卸
        self._unload_served = 0                 # 兑现过几次；等锁的 unload 靠它知道别人已经代办了
        self._unload_hits = 0                   # 其中真有模型可卸的有几次
        self._alone_until = 0.0                 # 在这以前不装在别人旁边（SQUEEZED_SEC）
        self._closed = False                    # shutdown 过了：不再加载；正在加载的那份加载完立即卸

    # ── 只读状态：绝不触发加载（/health 判据）────────────────────────────

    def status(self) -> dict:
        with self._state_lock:
            return {
                "loaded": self._backend is not None,
                "loading": self._loading,
                "device": self._device,
                "model": self._model,
                "requested": self._requested,
                "loadCount": self._load_count,
                "unloadCount": self._unload_count,
                "idleUnloadSec": self._idle_sec,
                "handoffCount": self._handoff_count,
                "computeReport": dict(getattr(self._backend, "compute_report", {})),
            }

    def _make(self, model: str) -> Backend:
        """按名造后端；工厂不收参数（老式）就裸调。"""
        try:
            return self._factory(model)
        except TypeError as exc:
            if "positional argument" not in str(exc) and "takes 0" not in str(exc):
                raise
            return self._factory()

    def _same_model(self, requested: str) -> bool:
        """已加载的那份能不能直接服务这个请求：名字相同，或请求的正是 auto 实际挑中的那份。"""
        if not requested or requested == self._requested:
            return True
        return bool(self._model) and requested == self._model

    @property
    def load_count(self) -> int:
        with self._state_lock:
            return self._load_count

    @property
    def unload_count(self) -> int:
        with self._state_lock:
            return self._unload_count

    @property
    def loaded(self) -> bool:
        with self._state_lock:
            return self._backend is not None

    # 这里【故意没有】探测设备的方法：组件登记约定 §2.2 要求空转要轻，
    # 第一发转写请求之前不许 import torch。想提前看环境请用 `python -m ruyi_asr_shim doctor`。

    # ── 主路径 ────────────────────────────────────────────────────────────

    def transcribe(self, pcm: AudioBuffer, language: str | None = None, prompt: str | None = None,
                   model: str | None = None, gone: Callable[[], bool] | None = None, no_room: str = "") -> dict:
        """no_room：显卡没有位置时问的人要怎样。"refuse"：马上抛 NoRoom，他有更快的办法。"processor"：马上改在处理器上算。
        没说的照旧：先等一会儿显卡，等不到再用处理器。
        gone() 答得出「问的人还在不在」。长录音要算好几分钟，如意等到两分钟就不等了：每算完一段问一次，不在就停，
        后面排着的那一句话才不用等它算完。只是有人想卸载、而问的人还在等，不停：那段文字还有人要。"""
        def checkpoint() -> None:
            with self._state_lock:
                closed = self._closed
            if closed:
                raise EngineError("服务正在退出，没有转完")
            if gone is not None and gone():
                raise CallerGone("问的人已经挂断")

        # 锁住整段：加载与推理都在里面。`with` 保证抛异常时锁一定被放开（判据之一）。
        with self._in_line(no_room == "refuse"):
            try:
                checkpoint()   # 排队的时候就走了的，不为它加载模型
                self._yield_if_contended()
                model = str(model or "")
                backend = self._ensure_loaded(model, no_room)
                if no_room == "refuse" and getattr(backend, "without_room", False):
                    backend = self._look_for_room_again(backend, model)
                for second in (False, True):
                    if hasattr(backend, "checkpoint"):
                        backend.checkpoint = checkpoint
                    try:
                        result = backend.transcribe(pcm, language, prompt)
                        break
                    except UnsupportedAudioError:
                        raise
                    except EngineError:
                        raise
                    except Exception as exc:
                        if second or not getattr(backend, "ran_out_beside", lambda _exc: False)(exc):
                            if no_room == "refuse" and getattr(backend, "ran_out", lambda _exc: False)(exc):
                                raise NoRoom("显存不够") from exc
                            raise EngineError(str(exc)[:400] or type(exc).__name__) from exc
                    finally:
                        with self._state_lock:
                            self._last_used = self._clock()
                    # 和别人同时用着显卡，显存不够了：这一句不能丢，让开以后再算一次。出了 except 才卸，错误里还攥着显存。
                    self._alone_until = self._clock() + SQUEEZED_SEC
                    self._unload_now("和别的组件同时用显卡，显存不够了")
                    checkpoint()   # 问的人走了，就不为他再装一次
                    backend = self._ensure_loaded(model, no_room)
            finally:
                # 先兑现加载期间收到的卸载；没有的话，再看有没有别的组件在等显卡
                self._apply_pending_unload()
                self._yield_if_contended()
        if not isinstance(result, dict) or not isinstance(result.get("text", ""), str):
            raise EngineError("后端回了一个形状不对的结果")
        return result

    @contextlib.contextmanager
    def _in_line(self, refuse: bool):
        """排队拿 self._lock，先来先服务。refuse 的人有更快的办法：前面那一个自己也在等显卡，或者没有位置、正在处理器上算
        （长录音要好几分钟），就不陪着等。前面那一个正在显卡上算的，几秒就完，等它。

        不让他一小段一小段地去抢锁：每抢一次都排到最后，别人一句接一句时永远轮不到他。"""
        me, until = object(), time.monotonic() + HURRY_SEC
        with self._turn:
            self._line.append(me)
        try:
            with self._turn:
                while self._line[0] is not me:
                    self._turn.wait(.05 if refuse else None)
                    if refuse and self._line[0] is not me and time.monotonic() >= until:
                        ahead = self._arriving or self._backend
                        if getattr(ahead, "in_queue", False) or getattr(ahead, "without_room", False):
                            raise NoRoom("显卡现在没有位置，前面还有别人")
            with self._lock:
                yield
        finally:
            with self._turn:
                self._line.remove(me)
                self._turn.notify_all()

    def _look_for_room_again(self, backend, model: str) -> Backend:
        """调用方已持有 self._lock。手上这份跑在处理器上，只因为装的时候显卡没有位置；问的人不要处理器算的。
        现在有位置就换过去，没有就说一声。说不准的，用手上这份。"""
        room = getattr(backend, "room_now", lambda: None)()
        if room:
            self._unload_now("显卡有位置了")
            return self._ensure_loaded(model, "refuse")
        if room is False:
            raise NoRoom("显卡现在没有位置")
        return backend

    def _ensure_loaded(self, requested: str = "", no_room: str = "") -> Backend:
        """调用方已持有 self._lock。"""
        requested = requested or self._default_model
        with self._state_lock:
            if self._closed:
                raise EngineError("服务正在退出，不再加载模型")
            if self._backend is not None and self._same_model(requested):
                return self._backend
            stale = self._backend
            self._backend = None
        if stale is not None:
            # 换模型：先把旧的卸干净（显存里最多一份），再加载新的。
            with self._state_lock:
                self._unload_count += 1
                self._device = "unknown"
            self._do_unload(stale)
            LOG.info("换模型：已卸载 %s，改加载 %s", self._model or self._requested or "-", requested or "-")
        with self._state_lock:
            if self._closed:
                raise EngineError("服务正在退出，不再加载模型")
            self._loading = True
            self._stop_wait.clear()  # 上一次加载留下的「别等显卡了」不作数；关闭之后走不到这里
        t0 = self._clock()
        ok, backend = False, None
        try:
            backend = self._make(requested)
            if hasattr(backend, "cancel_wait"):
                backend.cancel_wait = self._stop_wait
            backend.hurry, backend.refuse = bool(no_room), no_room == "refuse"
            backend.alone = lambda: self._clock() < self._alone_until   # 装好以后也还要问，所以给的是问法
            self._arriving = backend
            backend.load()
            ok = True
        except (UnsupportedAudioError, NoRoom):
            raise
        except Squeezed:
            LOG.info("装在旁边没有成，照旧排队")
        except Exception as exc:
            LOG.error("模型加载失败：%s", str(exc)[:400])
            raise EngineError("模型加载失败：" + (str(exc)[:400] or type(exc).__name__)) from exc
        finally:
            self._arriving = None
            if getattr(backend, "failed_beside", False):
                self._alone_until = self._clock() + SQUEEZED_SEC
            elif ok and getattr(backend, "gpu_resident", False) and not getattr(backend, "compute_report", {}).get("beside"):
                self._alone_until = 0.0
            if not ok:
                with self._state_lock:
                    self._loading = False
        if not ok:   # 只有 Squeezed 走到这里；这一次不会再装在旁边，所以不会没完没了
            return self._ensure_loaded(requested, no_room)
        with self._state_lock:
            self._loading = False
            closed = self._closed
            if not closed:
                self._backend = backend
                self._requested = requested
                self._load_count += 1
                self._device = getattr(backend, "device", "unknown")
                self._model = str(getattr(backend, "resolved_model", "") or "")
                self._last_used = self._clock()
        if closed:
            # 加载期间 shutdown 了（看门狗：如意没了）：刚加载的这份就地卸掉，别留占显存的孤儿
            self._do_unload(backend)
            LOG.info("加载完时服务已在退出：刚加载的模型已卸载")
            raise EngineError("服务正在退出，刚加载完的模型已卸载")
        LOG.info("模型已加载 device=%s model=%s load_ms=%d", self._device, self._model or "-", int((self._clock() - t0) * 1000))
        self._start_reaper()
        return backend

    def unload_now(self) -> bool:
        """立刻卸载；卸了回 True，没加载／正在加载回 False（区别见 request_unload）。"""
        return self.request_unload() == UNLOADED

    def request_unload(self) -> str:
        """立刻卸载（如意：用户把语音识别切走了）。回 UNLOADED / NOT_LOADED / LOADING。
        在途推理等它转完再卸（几秒）；正在加载（首次在线下载可能好几分钟）就不等：马上回 LOADING，
        加载完、在途那一发转完就卸。加载若还停在「排队等显卡」，那次等待当场取消。

        先记一笔再等锁：别的请求一发接一发时，等锁的这边可能一直抢不到，那就由拿着锁的那一发转完后代办。"""
        with self._state_lock:
            self._unload_pending = True
            seen, hits = self._unload_served, self._unload_hits
        while True:
            mine = self._lock.acquire(timeout=0.05)
            try:
                with self._state_lock:   # 拿到锁也要再看一眼：可能刚刚有人代办完才放的锁
                    if self._unload_served != seen:
                        return UNLOADED if self._unload_hits != hits else NOT_LOADED
                    if self._loading:
                        self._stop_wait.set()
                        return LOADING
                if mine:
                    return UNLOADED if self._serve_unload("已按请求") else NOT_LOADED
            finally:
                if mine:
                    self._lock.release()

    def _serve_unload(self, why: str) -> bool:
        """调用方已持有 self._lock。兑现记下的卸载请求，并告诉所有在等的人办完了。"""
        did = self._unload_now(why)
        with self._state_lock:
            self._unload_pending = False   # 卸完才清：卸载途中又来的请求也算办完了（锁没放，不可能又加载了一份）
            self._unload_served += 1
            self._unload_hits += did
        return did

    def _apply_pending_unload(self) -> None:
        """调用方已持有 self._lock。这一发转写（或加载失败）期间收到过 unload：现在兑现。"""
        with self._state_lock:
            pending = self._unload_pending
        if pending:
            self._serve_unload("转写期间收到过卸载请求，这一发已结束")

    def _yield_if_contended(self):
        # Caller holds the inference lock. Never interrupt a running transcription.
        if self._backend is not None and getattr(self._backend, "contended", lambda: False)():
            if self._unload_now("别的组件在等显卡"):
                with self._state_lock:
                    self._handoff_count += 1
                return True
        return False

    def _leave_if_crowded(self):
        """调用方已持有 self._lock。和别人同时用着显卡，显存却快满了：空闲着就先走。"""
        if self._backend is None or not getattr(self._backend, "crowded", lambda: False)():
            return False
        return self._unload_now("显存快满了")

    def _return_to_gpu(self):
        """调用方已持有 self._lock。排队没排上才跑在 CPU 的那份，显卡空下来就卸掉，下一发请求重新上显卡。"""
        if self._backend is None or not getattr(self._backend, "gpu_free_again", lambda: False)():
            return False
        return self._unload_now("显卡已空闲")

    def _unload_now(self, why="已按请求"):
        """Caller holds self._lock."""
        with self._state_lock:
            backend = self._backend
            if backend is None:
                return False
            self._backend = None
            self._unload_count += 1
            self._device = "unknown"
            name = self._model or self._requested
        self._do_unload(backend)
        LOG.info("%s，卸载模型 %s", why, name or "-")
        return True

    # ── 空闲卸载 ──────────────────────────────────────────────────────────

    def _start_reaper(self) -> None:
        if self._idle_sec <= 0 and not self._shares_gpu(self._backend):
            return
        with self._state_lock:
            if self._reaper is not None and self._reaper.is_alive():
                self._wake.set()
                return
            self._reaper = threading.Thread(target=self._reap_loop, name="asr-idle-unload", daemon=True)
            th = self._reaper
        th.start()

    @staticmethod
    def _shares_gpu(backend) -> bool:
        """占着显卡，或者在等显卡空出来：两种都要勤看队列。"""
        return bool(getattr(backend, "gpu_resident", False) or getattr(backend, "waits_for_gpu", False))

    def _reap_loop(self) -> None:
        # 轮询间隔取空闲阈值的 1/4，夹在 [0.05s, 30s]：阈值调到 5 秒做验收时也能准时卸。
        while not self._stop.is_set():
            with self._state_lock:
                if self._backend is None:
                    self._reaper = None
                    return
                shared = self._shares_gpu(self._backend)
            interval = .5 if shared else 30.0
            if self._idle_sec:
                interval = min(interval, max(.05, self._idle_sec / 4.0))
            self._wake.wait(interval)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                if self._lock.acquire(blocking=False):
                    try:
                        self._yield_if_contended() or self._leave_if_crowded() or self._return_to_gpu()
                    finally:
                        self._lock.release()
                self.maybe_unload_idle()
            except Exception:  # 守护线程绝不能把自己搞死
                LOG.exception("空闲卸载线程出错")

    def maybe_unload_idle(self) -> bool:
        """到点且不忙就卸载，回 True 表示确实卸了。忙的时候直接跳过，下一轮再说。"""
        if self._idle_sec <= 0:
            return False
        with self._state_lock:
            if self._backend is None:
                return False
            idle = self._clock() - self._last_used
        if idle < self._idle_sec:
            return False
        # 拿不到串行锁 = 正在推理，这轮放弃（绝不打断在途请求）。
        if not self._lock.acquire(blocking=False):
            return False
        try:
            with self._state_lock:
                if self._backend is None:
                    return False
                if self._clock() - self._last_used < self._idle_sec:
                    return False  # 刚被用过，收手
                backend = self._backend
                self._backend = None
                self._unload_count += 1
                self._device = "unknown"
            self._do_unload(backend)
            LOG.info("空闲 %d 秒，已卸载模型并释放显存", self._idle_sec)
            return True
        finally:
            self._lock.release()

    @staticmethod
    def _do_unload(backend: Backend) -> None:
        try:
            backend.unload()
        except Exception:
            LOG.exception("卸载后端时出错（忽略）")

    def shutdown(self) -> None:
        """退出时调（看门狗也走这里）。正在加载就不等：立刻返回，加载完那一刻看到已关闭会就地卸掉
        （还在排队等显卡的，那次等待当场取消）；在途推理等它算完手上这一段（最多半分钟的声音）再卸。"""
        self._stop.set()
        self._wake.set()
        while True:   # 关闭标记一置，排着队的请求都会立刻失败，所以这里总能等到锁
            with self._state_lock:
                self._closed = True
                loading = self._loading
                if loading:
                    self._stop_wait.set()
            if loading:
                LOG.info("退出时模型还在加载：不等它，加载完立即卸载")
                return
            if self._lock.acquire(timeout=0.05):
                break
        try:
            with self._state_lock:
                backend = self._backend
                self._backend = None
                self._device = "unknown"
            if backend is not None:
                self._do_unload(backend)
        finally:
            self._lock.release()


# ── Qwen3-ASR 后端（真正碰 torch/transformers 的那一层）────────────────────
# 具体加载与调用形状见 asr-shim/docs/backend-notes.md（含查证来源与日期）。

def make_backend(model_repo: str, model_dir: str = "", device: str = "auto",
                 dtype: str = "auto", models_root: str = "", prefer: str = "small") -> Backend:
    from .qwen_backend import Qwen3AsrBackend

    return Qwen3AsrBackend(model_repo=model_repo, model_dir=model_dir,
                           device=device, dtype=dtype, models_root=models_root, prefer=prefer)
