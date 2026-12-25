import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import hashlib,io,json,os,shutil,subprocess,sys,time,wave,zipfile
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8",line_buffering=True)
OLD,NEW=Path(EVAL+"previous/RuyiToolbox-0.1.2-Windows-x64.zip"),Path(EVAL+"package/b3/RuyiToolbox-0.1.3-Windows-x64.zip")
MAIN=Path(SRC+""); REAL=Path(__import__("os").path.expanduser("~/.ruyi-toolbox/components")); S=Path(EVAL+"scratch")
fails=[]
def ok(c,name,more=""):
    print(("PASS " if c else "FAIL ")+name,more if not c or more else ""); c or fails.append(name)
class Profile:
    def __init__(self,base):
        self.home=Path(base); (self.home/"AppData/Local/Temp").mkdir(parents=True); (self.home/"AppData/Roaming").mkdir(); (self.home/"Downloads").mkdir()
        h=str(self.home); self.env={"SystemRoot":"C:\\Windows","windir":"C:\\Windows","SystemDrive":"C:","ComSpec":"C:\\Windows\\System32\\cmd.exe","PATHEXT":".COM;.EXE;.BAT;.CMD","PATH":"C:\\Windows\\System32;C:\\Windows;C:\\Windows\\System32\\WindowsPowerShell\\v1.0","PROCESSOR_ARCHITECTURE":"AMD64","NUMBER_OF_PROCESSORS":os.environ.get("NUMBER_OF_PROCESSORS","4"),
          "USERPROFILE":h,"HOMEDRIVE":"C:","HOMEPATH":h[2:],"LOCALAPPDATA":h+"\\AppData\\Local","APPDATA":h+"\\AppData\\Roaming","TEMP":h+"\\AppData\\Local\\Temp","TMP":h+"\\AppData\\Local\\Temp","USERNAME":"测试",
          **{k:"http://127.0.0.1:9" for k in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY")}}      # no way out
        self.root=self.home/"AppData/Local/RuyiToolbox"; self.records=self.home/".ruyi-toolbox/components"
    def unpack(self,zip_):
        to=self.home/"Downloads"/zip_.stem
        with zipfile.ZipFile(zip_) as z: z.extractall(to)
        return to
    def run(self,folder,*args,keys=None,limit=1800):
        t=time.time(); r=subprocess.run(["cmd","/d","/c","call",str(Path(folder)/"组件管理器.cmd"),*map(str,args)],env=self.env,cwd=str(folder),input=keys if keys is not None else "",capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=limit)
        print("  > 组件管理器",*args,"→",r.returncode,"%.0f s"%(time.time()-t)); r.took=time.time()-t; return r
    def record(self,cid):
        p=self.records/(cid+".json"); return json.loads(p.read_text("utf-8")) if p.is_file() else None
    def doctor(self,folder,*more):
        r=self.run(folder,"doctor","--json",*more); d=json.loads(r.stdout); return d,{c["id"]:(c["version"],c["ok"],[(k["name"],k["code"]) for k in c["checks"] if k["status"]!="passed"]) for c in d["components"]}
def tail(r): return (r.stdout+r.stderr).strip()[-700:]
def ruyi(p,*a):
    r=subprocess.run(["node",EVAL+"package/ruyi321.js",str(p.records.parent),*a],capture_output=True,text=True,encoding="utf-8",timeout=600); out="\n".join(l for l in r.stdout.splitlines() if l.split(" ")[0] in ("PROTECTION","CLIP","LIVE","SERVICES","ERR")); print("  "+out.replace("\n","\n  ")); return out
SHIM="--shim" in sys.argv
base=Path(EVAL+"profiles/cm13/user one"); assert not base.exists(),"start with an empty place"
p=Profile(base); p.records.mkdir(parents=True)
# ── the user of today: two recognisers installed by script (their registrations are copied, the folders only read)
ids=["asr-stream","audio-notes"]+(["asr-shim"] if SHIM else [])
for c in ids:
    if c!="audio-notes": shutil.copyfile(REAL/(c+".json"),p.records/(c+".json"))
before={c:(p.records/(c+".json")).read_bytes() for c in ids if c!="audio-notes"}
print("== 1 the published 0.1.2 set"); a=p.unpack(OLD); r=p.run(a,keys="0\n"); ok(r.returncode==0 and (p.root/"组件管理器.cmd").is_file(),"the window opens and leaves a manager in its place",tail(r) if r.returncode else "")
for c,v in (("asr-stream","0.2.2"),("audio-notes","0.1.2"),("asr-shim","0.2.3")):
    if c in ids:
        r=p.run(a,"install",a/"packages"/("%s-%s.ruyi.zip"%(c,v))); ok(r.returncode==0 and p.record(c)["version"]==v,"installed "+c+" "+v,tail(r) if r.returncode else "")
old={c:p.record(c) for c in ids}; ok(all(r.get("sendsOut") is False for r in old.values()),"0.1.2 says that nothing leaves")
d,s=p.doctor(p.root); ok(d["ok"],"check of the 0.1.2 set",str(s)); print("  resident manager:",sorted(x.name for x in (p.root/"manager").iterdir()))
# ── a recording that is left half done
sys.path.insert(0,str(S)); from mcp1 import Client
def notes():
    r=p.record("audio-notes")["run"]; return Client([r["command"],*r["args"]],{**p.env,**r.get("env",{})})
c=notes(); t=c.tool("notes_transcribe",path=str(S/"mf/long20.wav")); job=t["id"]; e=time.time()+240
while time.time()<e and (t.get("sentences") or 0)<20: time.sleep(1); t=c.tool("notes_status",id=job)
print("  0.1.2 at work:",{k:t.get(k) for k in ("state","progress","sentences")}); log=next((p.root/"work").rglob("log.jsonl")); half=log.read_text("utf-8").count("\n")
subprocess.run(["taskkill","/PID",str(c.p.pid),"/T","/F"],capture_output=True); time.sleep(2)
for q in subprocess.run(["powershell","-NoProfile","-Command","Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ? { $_.CommandLine -match 'ry\\\\cm13\\\\' } | % { $_.ProcessId }"],capture_output=True,text=True).stdout.split(): print("  still there:",q); subprocess.run(["taskkill","/PID",q,"/T","/F"],capture_output=True)
ok((t.get("sentences") or 0)>=20 and t["state"]=="running","a recording is half done under 0.1.2",str(t)[:200])
print("== 2 new packages beside the old manager"); b=p.unpack(NEW); (p.root/"packages").mkdir(exist_ok=True)
for f in (b/"packages").iterdir(): shutil.copyfile(f,p.root/"packages"/f.name)
r=p.run(p.root,"update"); print("  the old manager says:",tail(r)[-400:]); kept={c:p.record(c)["version"] for c in ids}; print("  versions now:",kept)
print("== 3 update with 0.1.3"); r=p.run(b,keys="0\n"); ok("0.1.3" in (p.root/"组件管理器.cmd").read_text("ascii"),"opening the new window puts the new manager in place"); r=p.run(b,"update"); print("  "+tail(r).replace("\n","\n  ")); ok(r.returncode==0,"update of all"); new={"asr-stream":"0.2.3","audio-notes":"0.1.3","asr-shim":"0.2.4"}
ok(all(p.record(c)["version"]==new[c] for c in ids),"all are the new versions"); ok(all(p.record(c).get("sendsOut") is False for c in ids),"all say that nothing leaves the computer")
print("  resident manager:",sorted(x.name for x in (p.root/"manager").iterdir()),(p.root/"组件管理器.cmd").read_bytes()[:90])
d,s=p.doctor(p.root,"--deep"); ok(d["ok"],"deep check with the resident manager",str(s))
print("== 4 Ruyi 3.2.1 with protection on"); out=ruyi(p,"asr-stream","sensevoice-small","zipformer-bilingual-zh-en",str(S/"tts/s00.wav")); ok("CLIP 200" in out and "LIVE 200" in out,"a clip and live speech are recognised under protection")
if SHIM: out=ruyi(p,"asr-shim","-","-","-"); ok('"asr-shim","version":"0.2.4"' in out.replace('"id":',"") ,"asr-shim is seen in its new version")
print("== 5 the half-done recording under 0.1.3"); c=notes(); t=c.tool("notes_status",id=job); print("  same job:",{k:t.get(k) for k in ("state","progress","sentences","error")}); begin=time.time(); first=t.get("sentences")
while t.get("state") in ("queued","running") and time.time()-begin<900: time.sleep(2); t=c.tool("notes_status",id=job)
print("  end:",t.get("state"),(t.get("result") or {}).get("sentences"),"%.0f s"%(time.time()-begin)); ok(t.get("state")=="done","it is finished by the new version",str(t)[:300]); ok((first or 0)>=20,"and went on from where it was",str(first)); c.p.stdin.close(); time.sleep(3)
print("== 6 back and forth")
for cid in ids:
    r=p.run(p.root,"rollback",cid); x=p.record(cid); ok(r.returncode==0 and {k:v for k,v in x.items() if k!="registeredAt"}=={k:v for k,v in old[cid].items() if k!="registeredAt"},"back: %s %s, registered as before"%(cid,x["version"]),tail(r) if r.returncode else "")
d,s=p.doctor(p.root); ok(d["ok"],"check after going back",str(s))
out=ruyi(p,"asr-stream","sensevoice-small","-",str(S/"tts/s00.wav")); ok("CLIP 200" in out,"0.2.2 from the manager also works under protection")
for cid in ids: r=p.run(p.root,"rollback",cid); ok(p.record(cid)["version"]==new[cid],"forward again: "+cid)
for cid in before:
    r=p.run(p.root,"rollback",cid,"--to","external"); ok((p.records/(cid+".json")).read_bytes()==before[cid],"back to the script installation, byte for byte: "+cid)
    r=p.run(p.root,"rollback",cid); ok(p.record(cid)["version"]==new[cid],"and to the manager's again: "+cid,p.record(cid)["version"])
print("== 7 remove")
r=p.run(p.root,"uninstall","asr-stream","--level","registration"); ok(p.record("asr-stream") is None and (p.root/"components/asr-stream").is_dir(),"switched off, files kept"); r=p.run(p.root,"rollback","asr-stream"); ok(p.record("asr-stream") and p.record("asr-stream")["version"]=="0.2.3","switched on again")
work=sorted(str(x.relative_to(p.root)) for x in (p.root/"work").rglob("*") if x.is_file())
for cid in ids: r=p.run(p.root,"uninstall",cid,"--level","program"); ok(p.record(cid) is None and not any((p.root/"components"/cid).glob("*/")) if (p.root/"components"/cid).exists() else p.record(cid) is None,"program removed: "+cid,tail(r) if r.returncode else "")
ok(sorted(str(x.relative_to(p.root)) for x in (p.root/"work").rglob("*") if x.is_file())==work and work,"the transcripts are still there",str(len(work))); r=p.run(p.root,"list"); print("  "+tail(r).replace("\n","\n  "))
print("== 8 a new profile, only 0.1.3, no network"); q=Profile(EVAL+"profiles/cm13/张 三"); n=q.unpack(NEW); r=q.run(n,keys="0\n"); ok((q.root/"组件管理器.cmd").is_file(),"the window opens under a Chinese name",tail(r)); r=q.run(n,"install",n/"packages/asr-stream-0.2.3.ruyi.zip"); ok(r.returncode!=0 and "缺少模型" in r.stdout+r.stderr and q.record("asr-stream") is None,"without the model it says so and registers nothing",tail(r))
r=q.run(n,keys="1\n1\n0\n"); print("  asr-shim on a new computer: "+" | ".join(l.strip() for l in r.stdout.splitlines() if "接管" in l or "下载" in l)[:300]); ok("接管" in r.stdout and "从哪里下载" not in r.stdout,"what can only be taken over is said at once")
r=q.run(n,keys="1\n2\nn\n0\n"); print("  menu: "+" | ".join(l.strip() for l in r.stdout.splitlines() if "交给它的内容" in l or "你的文字" in l or "许可" in l)[:400]); ok("交给它的内容：组件自己写明，不离开这台电脑" in r.stdout,"the menu says what happens to the content before installing")
full=Path(EVAL+"package/full/asr-stream-0.2.3-with-models.ruyi.zip"); r=q.run(n,"install",full); ok(r.returncode==0 and q.record("asr-stream")["version"]=="0.2.3","installed from a package with models",tail(r) if r.returncode else ""); r=q.run(n,"install",n/"packages/audio-notes-0.1.3.ruyi.zip"); ok(r.returncode==0,"audio-notes takes the model it already has",tail(r) if r.returncode else ""); d,s=q.doctor(q.root,"--deep"); ok(d["ok"],"deep check",str(s))
out=ruyi(q,"asr-stream","sensevoice-small","zipformer-bilingual-zh-en",str(S/"tts/s00.wav")); ok("CLIP 200" in out and "LIVE 200" in out,"recognised under protection, Chinese name")
for cid in ("audio-notes","asr-stream"): r=q.run(q.root,"uninstall",cid,"--level","all","--yes"); ok(q.record(cid) is None,"removed completely: "+cid,tail(r) if r.returncode else "")
print("left in the place of the manager:",sorted(x.name for x in q.root.iterdir()),"components:",sorted(x.name for x in (q.root/"components").iterdir()) if (q.root/"components").exists() else [])
print("RESULT",len(fails),"failed",fails)
