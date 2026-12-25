# pack.sh <source> <out>
export HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 PYTHONDONTWRITEBYTECODE=1
PY=$RUYI_PYTHON; C=$RUYI_EVAL/wheels
mkdir -p $2/packages; cd $1
for c in asr-shim asr-stream audio-notes scan-text; do $PY manager/pack.py $c --wheels $C --out $2/packages 2>&1 | tail -1; done
$PY manager/build.py --packages $2/packages --cache $C --out $2 2>&1 | tail -1
