"""Where things lie on this computer. Set these before running anything here; see README.md."""
import os
def _at(name, usual=""):
    return (os.environ.get(name) or usual).replace("\\", "/").rstrip("/")
SRC = _at("RUYI_SRC", os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))   # this repository
EVAL = _at("RUYI_EVAL", os.path.join(os.path.expanduser("~"), "ruyi-eval")) + "/"   # a folder for data, not in Git
WORKBENCH = _at("RUYI_WORKBENCH")   # a checkout of ruyi-workbench-oss
MODELS = _at("RUYI_MODELS", EVAL + "models") + "/"   # PP-OCRv6_small_det_onnx and PP-OCRv6_small_rec_onnx
PYTHON = _at("RUYI_PYTHON", "python")   # an environment with the packages in README.md
