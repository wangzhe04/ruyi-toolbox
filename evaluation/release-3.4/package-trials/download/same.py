"""The complete download, as a user has it: published component manager 0.1.3, Audio notes, modelscope.cn, an invented profile on D:. Deleted afterwards."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import hashlib,json,os,shutil,subprocess,sys,time,zipfile
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8",line_buffering=True)
ZIP=Path(EVAL+"out/toolbox-3.3/RuyiToolbox-0.1.3-Windows-x64.zip"); S=Path(EVAL+"scratch"); sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(ZIP)=="30ecf52e7013adc25fe972c164944eb356206855bc3efafcc57c35d0de025829"; print("the published archive")
home=Path(EVAL+"dl/测试 二"); assert not home.exists(); (home/"AppData/Local/Temp").mkdir(parents=True); (home/"AppData/Roaming").mkdir(); h=str(home)
env={"SystemRoot":"C:\\Windows","windir":"C:\\Windows","SystemDrive":"C:","ComSpec":"C:\\Windows\\System32\\cmd.exe","PATHEXT":".COM;.EXE;.BAT;.CMD","PATH":"C:\\Windows\\System32;C:\\Windows","NUMBER_OF_PROCESSORS":"12",
     "USERPROFILE":h,"HOMEDRIVE":"D:","HOMEPATH":h[2:],"LOCALAPPDATA":h+"\\AppData\\Local","APPDATA":h+"\\AppData\\Roaming","TEMP":h+"\\AppData\\Local\\Temp","TMP":h+"\\AppData\\Local\\Temp","USERNAME":"test"}
box=home/"set"; zipfile.ZipFile(ZIP).extractall(box); pack=box/"packages/audio-notes-0.1.3.ruyi.zip"
want={(m["id"],f):v for m in json.loads(zipfile.ZipFile(pack).read("component.json"))["models"] for f,v in m["files"].items()}; print("the list:",want)
def run(*a,limit=3000):
    t=time.time(); r=subprocess.run(["cmd","/d","/c","call",str(box/"组件管理器.cmd"),*map(str,a)],env=env,cwd=str(box),input="",capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=limit); print("> 组件管理器",*a,"→",r.returncode,"%.0f s"%(time.time()-t)); print("\n".join("   "+l for l in (r.stdout+r.stderr).splitlines() if l.strip())[-1500:]); return r
try:
    r=run("install",EVAL+"dl/p/audio-notes-0.1.3-with-models.ruyi.zip"); root=home/"AppData/Local/RuyiToolbox"
    got=[p for p in home.rglob("*") if p.is_file() and p.name in ("model.int8.onnx","tokens.txt")]; print("files:",[(str(p.relative_to(home)),p.stat().st_size) for p in got])
    big=[(str(p.relative_to(home)),p.stat().st_size) for p in home.rglob("*") if p.is_file() and p.suffix in(".onnx",".part",".bin",".txt") and p.stat().st_size>100000 and "set" not in p.relative_to(home).parts[:1]]; print("anything else large:",[b for b in big if not b[0].endswith(("model.int8.onnx","tokens.txt"))])
    for (mid,f),v in want.items():
        for p in got:
            if p.name==f: print("  %s %s"%(f,"exactly as in the list" if (p.stat().st_size,sha(p))==((v["bytes"],v["sha256"]) if isinstance(v,dict) else tuple(v[:2])) else "DIFFERENT"))
    run("doctor","--deep")
    rec=json.loads((home/".ruyi-toolbox/components/audio-notes.json").read_text("utf-8"))["run"]; sys.path.insert(0,str(S)); from mcp1 import Client
    c=Client([rec["command"],*rec["args"]],{**env,**rec.get("env",{})}); t=c.tool("notes_transcribe",path=str(S/"tts/s00.wav"))
    names=[x["name"] for x in c.req("tools/list",{})["result"]["tools"]]; read=next(n for n in names if n not in("notes_transcribe","notes_status","notes_cancel"))
    while t.get("state") in ("queued","running"): time.sleep(1); t=c.tool("notes_status",id=t["id"])
    print("recognised:",t.get("state"),json.dumps(c.tool(read,id=t["id"]),ensure_ascii=False)[:300]); c.p.stdin.close(); c.p.wait(20)
finally:
    if "--keep" not in sys.argv:
        time.sleep(2); shutil.rmtree(home,ignore_errors=True); print("deleted:",not home.exists())
