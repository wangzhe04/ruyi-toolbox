# run.sh <model> <out> <rules> <files> [source]
T="$RUYI_SRC/asr-shim"
export PYTHONWARNINGS=ignore PYTHONPATH="${5:-$RUYI_SRC/asr-shim}" PYTHONDONTWRITEBYTECODE=1 RUYI_ASR_MODELS_ROOT="$T/models" RUYI_COMPUTE_HOME="$RUYI_EVAL/compute" LOCALAPPDATA="$RUYI_EVAL/local" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
cd $RUYI_EVAL/. && "$T/.venv-rocm/Scripts/python.exe" -B measure.py $1 $2 $3 $4
