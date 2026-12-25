import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,sys,time,os
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8",line_buffering=True); S=EVAL+"scratch"; sys.path.insert(0,S); from mcp1 import Client
h=Path(EVAL+"dl/测试 用户"); r=json.loads((h/".ruyi-toolbox/components/audio-notes.json").read_text("utf-8"))["run"]
env={"SystemRoot":"C:\\Windows","PATH":"C:\\Windows\\System32","USERPROFILE":str(h),"LOCALAPPDATA":str(h/"AppData/Local"),"TEMP":str(h/"AppData/Local/Temp"),"HTTPS_PROXY":"http://127.0.0.1:9","HTTP_PROXY":"http://127.0.0.1:9",**r.get("env",{})}
print("command inside the test profile:",str(h) in r["command"]); c=Client([r["command"],*r["args"]],env); names=[t["name"] for t in c.req("tools/list",{})["result"]["tools"]]; print(names)
t=c.tool("notes_transcribe",path=S+"/tts/meet12.wav"); b=time.time()
while t.get("state") in ("queued","running"): time.sleep(1); t=c.tool("notes_status",id=t["id"])
print(t.get("state"),t.get("result"),"%.0f s"%(time.time()-b)); read=next(n for n in names if n not in("notes_transcribe","notes_status","notes_cancel")); print(read,json.dumps(c.tool(read,id=t["id"]),ensure_ascii=False)[:420])
c.p.stdin.close(); c.p.wait(20)
