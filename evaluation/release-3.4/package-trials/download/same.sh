export HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 PYTHONDONTWRITEBYTECODE=1
PY=$RUYI_PYTHON
mkdir -p $RUYI_EVAL/dl/m && cp -r $RUYI_EVAL/package/models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17 $RUYI_EVAL/dl/m/
cd $RUYI_SRC && $PY manager/pack.py audio-notes --wheels $RUYI_EVAL/wheels --out $RUYI_EVAL/dl/p --with-models $RUYI_EVAL/dl/m | tail -1
cd $RUYI_EVAL/dl && sed -e 's#r=run("install",pack,"--online","--from","modelscope.cn")#r=run("install","$RUYI_EVAL/dl/p/audio-notes-0.1.3-with-models.ruyi.zip")#' -e 's#测试 用户#测试 二#' -e 's#while t.get("state") in#names=[x["name"] for x in c.req("tools/list",{})["result"]["tools"]]; read=next(n for n in names if n not in("notes_transcribe","notes_status","notes_cancel"))\n    while t.get("state") in#' -e 's#c.tool("notes_text",id=t\["id"\])#c.tool(read,id=t["id"])#' run.py > same.py
python -X utf8 -B same.py
