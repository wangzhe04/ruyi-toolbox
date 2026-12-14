"""One trusted job directory per invocation. Never accept shell commands or output paths."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

PACKAGE = Path(__file__).resolve().parent
ENTRY = Path(os.environ.get("RUYI_TOOLBOX_HOME") or Path.home() / ".ruyi-toolbox") / "components/motion-reference.json"


def check():
    import imageio_ffmpeg
    import mediapipe as mp
    import cv2
    if not Path(mp.__file__).parent.joinpath("modules/pose_landmark/pose_landmark_full.tflite").is_file():
        raise FileNotFoundError("pose_landmark_full")
    with mp.solutions.pose.Pose(model_complexity=1):
        pass
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-version"], stdout=subprocess.DEVNULL, check=True)
    subprocess.run([sys.executable, "-I", "-c", "import bpy; print(bpy.app.version_string)"], check=True)
    print("motion-reference OK", cv2.__version__)


def register():
    check()
    entry = dict(schema=1, id="motion-reference", kind="worker", protocol="ruyi.motion.v1",
                 name="参考动作 · Blender", version="0.1.0",
                 run=dict(command=sys.executable, args=["-I", "-m", "ruyi_motion_reference", "run"],
                          cwd=str(PACKAGE.parent), env={}),
                 registeredAt=datetime.now(timezone.utc).isoformat())
    ENTRY.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=ENTRY.parent, delete=False) as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    os.replace(f.name, ENTRY)
    print(ENTRY)


def unregister():
    if ENTRY.exists():
        entry = json.loads(ENTRY.read_text(encoding="utf-8"))
        if entry["run"]["command"] != sys.executable or entry["protocol"] != "ruyi.motion.v1":
            raise ValueError("registration_owned_by_another_install")
        ENTRY.unlink()


def run():
    job = Path(json.loads(sys.stdin.buffer.readline(16384))["directory"])
    if not job.is_absolute() or not job.is_dir() or not job.name.startswith("ruyi-motion-"):
        raise ValueError("invalid_job")
    for script, args in [("reference", ["extract"]), ("blender", []), ("reference", ["compare"]), ("timeline", [])]:
        result = subprocess.run([sys.executable, "-I", str(PACKAGE / (script + ".py")), *args],
                                cwd=job, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if result.returncode:
            code = re.search(rb"MOTION_ERROR ([a-z_]{1,48})\s", result.stderr)
            print(json.dumps({"error": code[1].decode() if code else script + "_failed"}))
            sys.exit(2)
    print('{"ok":true}')


if __name__ == "__main__":
    {"register": register, "unregister": unregister, "selfcheck": check, "run": run}[sys.argv[1]]()
