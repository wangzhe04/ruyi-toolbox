"""One trial with the real speech model and a stand-in for a motion job, on the real card. About three minutes.

It changes nothing: no port, no registration, a queue folder of its own. The stand-in obeys the published rules
(ticket, one look at the memory, 2 GB on the card, real computing) and uses the queue file of this repository.
`--invented` runs the same steps on an invented card, to try the script itself.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SHIM = HERE.parents[1] / "asr-shim"
sys.path.insert(0, str(SHIM))
MIB = 1024 * 1024


def fakes(who):
    sys.path.insert(0, str(SHIM / "tests"))
    import invented_card
    from ruyi_asr_shim import card
    invented = invented_card.Card(os.environ["RUYI_INVENTED_CARD"])
    sys.modules.update(torch=invented_card.fake_torch(invented, who), transformers=invented_card.fake_transformers(invented, who, .5))
    card.nvidia_free = invented.free
    return invented_card, invented


def job(seconds, mib, invented):
    """A motion job in its own process: what the published engine does around its model."""
    from ruyi_asr_shim import ruyi_compute as compute
    if invented:
        helper, card = fakes("motion")
        waited, fits = helper.motion_job(compute, card, seconds, mib, wait=60)
    else:
        import torch
        ticket = compute.Lease("motion").acquire(60)
        try:
            fits, waited = bool(compute.preflight(torch, 2048)["fits"]), ticket.wait_ms
            if fits:
                block = torch.zeros((mib - 256) * MIB // 4, device="cuda")
                a, until = torch.randn(2048, 2048, device="cuda"), time.monotonic() + seconds
                while time.monotonic() < until:
                    a = torch.nn.functional.normalize(a @ a)
                    torch.cuda.synchronize()
                del block, a
            torch.cuda.empty_cache()
        finally:
            ticket.release()
    print(json.dumps(dict(waitedMs=waited, fits=fits)), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models-root", help="the folder `models` of the installed asr-shim")
    ap.add_argument("--wav", help="a sentence of 3 to 10 seconds; without it a soft tone is used")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--seconds", type=float, default=6)
    ap.add_argument("--invented", action="store_true")
    ap.add_argument("--job", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.job:
        return job(args.seconds, args.job, args.invented)

    area = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    os.environ.update(RUYI_COMPUTE_HOME=str(Path(area.name) / "queue"), RUYI_INVENTED_CARD=str(Path(area.name) / "card"), HF_HUB_OFFLINE="1")
    for name in ("RUYI_ASR_GPU_SHARE", "RUYI_ASR_GPU_WAIT_SEC", "RUYI_GPU_RESERVE_MIB", "RUYI_MOTION_ESTIMATE_MIB", "RUYI_KIMODO_ENCODER"):
        os.environ.pop(name, None)
    import numpy as np
    from ruyi_asr_shim import __version__, card, qwen_backend
    from ruyi_asr_shim.audio import AudioBuffer, decode_to_mono16k
    from ruyi_asr_shim.engine import EngineManager, NoRoom
    if args.invented:
        sys.path.insert(0, str(SHIM / "tests"))
        import invented_card
        invented_card.Card(os.environ["RUYI_INVENTED_CARD"], 16303, 1700)
        helper, fake = fakes("speech")
        make = lambda: helper.speech_backend(qwen_backend, fake)  # noqa: E731
    else:
        if not args.models_root:
            ap.error("--models-root is needed")
        make = lambda: qwen_backend.Qwen3AsrBackend("", models_root=args.models_root)  # noqa: E731
    if card.free() is None:
        raise SystemExit("The memory of one NVIDIA card cannot be read here; the old rules apply and there is nothing to try.")
    if args.wav:
        sentence = decode_to_mono16k(Path(args.wav).read_bytes())
    else:
        t = np.arange(16000 * 4) / 16000
        sentence = AudioBuffer((.05 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 16000)
    speech = EngineManager(make, idle_unload_sec=0)
    lowest = [card.free()]

    def say(**options):
        start = time.monotonic()
        try:
            speech.transcribe(sentence, **options)
            answer = "text"
        except NoRoom:
            answer = "no_room"
        lowest[0] = min(lowest[0], card.free())
        return round(1000 * (time.monotonic() - start)), answer

    def start_job(seconds, mib=2048):
        return subprocess.Popen([sys.executable, str(HERE / "trial.py"), "--job", str(mib), "--seconds", str(seconds)] + ["--invented"] * args.invented,
                                stdout=subprocess.PIPE)

    def result(child):
        out = child.communicate(timeout=120)[0]
        return json.loads(out) if child.returncode == 0 else dict(failed=child.returncode)

    out = dict(version=__version__, freeAtStartMiB=card.free())
    try:
        out["firstSentenceMs"] = say()[0]
        alone = [say()[0] for _ in range(8)]
        beside, jobs = [], []
        for _ in range(args.jobs):
            child = start_job(args.seconds)
            while child.poll() is None:
                beside.append(say()[0])
                time.sleep(.5)
            jobs.append(result(child))
        out.update(aloneMs=statistics.median(alone), besideMs=statistics.median(beside), besideWorstMs=max(beside), sentences=len(beside),
                   jobs=jobs, loads=speech.load_count, handoffs=speech.status()["handoffCount"], lowestFreeMiB=lowest[0])
        speech.unload_now()
        child = start_job(20)
        until = time.monotonic() + 40   # the job is computing: it has its ticket and its memory
        while card.others() != ["motion"] and time.monotonic() < until:
            time.sleep(.1)
        time.sleep(2)
        out["loadedBesideMs"] = say(no_room="refuse")
        out["besideReport"] = speech.status()["computeReport"]
        speech.unload_now()
        os.environ["RUYI_GPU_RESERVE_MIB"] = "65536"   # as if other programs had filled the card
        out["withoutRoomMs"] = say(no_room="refuse")
        os.environ.pop("RUYI_GPU_RESERVE_MIB")
        result(child)
    finally:
        speech.shutdown()
        time.sleep(1)
        out["freeAtEndMiB"] = card.free()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    good = (out["loads"] == 1 and all(j.get("fits") for j in out["jobs"]) and out["loadedBesideMs"][1] == "text" and out["withoutRoomMs"][1] == "no_room" and out["lowestFreeMiB"] >= 512)
    print("GOOD" if good else "LOOK AT IT")
    area.cleanup()


if __name__ == "__main__":
    main()
