"""入口。没有参数是 MCP 服务；worker 是它自己起的工人；doctor 是体检。"""
from __future__ import annotations

import os
from pathlib import Path
import sys

from . import __version__

STUDIO = "RUYI_AUDIO_NOTES_STUDIO"


def studio():
    from .jobs import Studio
    folder = os.environ.get(STUDIO) or ""
    if not os.path.isabs(folder):
        print("没有写明作品文件夹（%s）。请用组件管理器安装。" % STUDIO, file=sys.stderr)
        raise SystemExit(2)
    Path(folder).mkdir(parents=True, exist_ok=True)
    return Studio(folder)


def doctor() -> int:
    """真的载入模型，对着一秒静音听一遍；再问问系统有没有解码功能。不读用户的录音。"""
    import tempfile
    import wave
    import numpy as np
    from . import listen
    from .sound import RATE, SoundError, open_sound
    print("audio-notes %s" % __version__)
    ears = listen.make("auto")
    if list(ears.feed(np.zeros(RATE, np.int16))) + list(ears.close()):
        print("对着静音听出了文字，模型不正常。", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "silence.wav")
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(bytes(16000))
        try:
            sound = open_sound(path)
            count = sum(len(b) for b in sound.blocks())
            sound.close()
        except SoundError as exc:
            print(exc, file=sys.stderr)
            return 1
    if abs(count - RATE) > RATE // 20:
        print("声音解码不正常。", file=sys.stderr)
        return 1
    print("模型和声音解码都正常。")
    return 0


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if what == "doctor":
        return doctor()
    if what == "worker":
        from .work import main as work
        return work(studio())
    if what == "serve":
        from .server import Server, Service
        code = Server(Service(studio())).run()
        sys.stdout.flush()
        os._exit(code)   # 不等还在等状态的线程
    print("只认 serve、worker、doctor。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
