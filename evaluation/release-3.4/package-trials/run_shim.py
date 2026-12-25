import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,threading,http.client,socket; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
base=Path(EVAL+"profiles/cm13x/user three"); assert not base.exists()
p=Profile(base); p.records.mkdir(parents=True); shutil.copyfile(REAL/"asr-shim.json",p.records/"asr-shim.json"); a=p.unpack(OLD); p.run(a,keys="0\n")
r=p.run(a,"install",a/"packages/asr-shim-0.2.3.ruyi.zip"); ok(r.returncode==0,"0.1.2 set: asr-shim 0.2.3 taken over",tail(r) if r.returncode else "")
n=p.unpack(NEW); p.run(n,keys="0\n"); r=p.run(n,"install",n/"packages/asr-shim-0.2.4.ruyi.zip"); ok(r.returncode==0 and p.record("asr-shim")["version"]=="0.2.4","updated to asr-shim 0.2.4",tail(r) if r.returncode else "")
r=p.run(p.root,"rollback","asr-shim"); ok(p.record("asr-shim")["version"]=="0.2.3","back to 0.2.3",tail(r) if r.returncode else ""); r=p.run(p.root,"rollback","asr-shim"); ok(p.record("asr-shim")["version"]=="0.2.4","forward again",tail(r) if r.returncode else "")
cache=p.home/"AppData/Local"; run=p.record("asr-shim")["run"]; wav=(S/"tts/s00.wav").read_bytes(); long=(S/"tts/meet12.wav").read_bytes()
def body(sound,b="xx1"): return ("--%s\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nqwen3-asr-0.6b\r\n--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n"%(b,b)).encode()+sound+("\r\n--%s--\r\n"%b).encode()
HEAD={"Content-Type":"multipart/form-data; boundary=xx1"}
def req(method,path,data=None,head={},t=900):
    c=http.client.HTTPConnection("127.0.0.1",19790,timeout=t); b=time.time(); c.request(method,path,data,head); x=c.getresponse(); d=x.read(); c.close(); return x.status,json.loads(d),round(time.time()-b,1)
q=subprocess.Popen([run["command"],*run["args"]],cwd=run["cwd"],env={**p.env,**run.get("env",{}),"RUYI_ASR_PORT":"19790"},stdin=subprocess.DEVNULL,stderr=open(EVAL+"package/shim.log","w"),stdout=subprocess.DEVNULL)
try:
    for _ in range(200):
        try: print("  health",{k:v for k,v in req("GET","/health",t=5)[1].items() if k in("version","loaded")}); break
        except OSError: time.sleep(.3)
    for k in ("first clip, nothing compiled yet","second","third"):
        s,d,sec=req("POST","/v1/audio/transcriptions",body(wav),HEAD); print("  ",k,s,d.get("text") or d,sec,"s",flush=True)
    s,d,sec=req("POST","/v1/audio/transcriptions",body(long),HEAD); print("   a recording of 229 s to the end:",s,len(d.get("text") or ""),"characters",sec,"s",flush=True)
    c=http.client.HTTPConnection("127.0.0.1",19790,timeout=60); c.request("POST","/v1/audio/transcriptions",body(long),HEAD); time.sleep(3); c.sock.shutdown(socket.SHUT_RDWR); c.close()
    s,d,after=req("POST","/v1/audio/transcriptions",body(wav),HEAD); print("   the same recording, hung up after 3 s; the next sentence:",s,d.get("text") or d,after,"s",flush=True); time.sleep(1)
    said="caller hung up" in open(EVAL+"package/shim.log",encoding="utf-8",errors="replace").read(); ok(s==200 and said and after<sec*.7,"recognition stops when the caller has hung up","%s s instead of up to %s s"%(after,sec))
    h=req("GET","/health")[1]; print("  device",h.get("device")); print("  unload",req("POST","/v1/unload")[:2])
finally:
    q.terminate(); q.wait(60); print("  ended",q.returncode)
os.environ["CM012_LOCALAPPDATA"]=str(cache)
out=ruyi(p,"asr-shim","qwen3-asr-0.6b","-",str(S/"tts/s00.wav")); ok("CLIP 200" in out,"asr-shim 0.2.4 under protection, through Ruyi 3.2.1"); time.sleep(5)
r=p.run(p.root,"uninstall","asr-shim","--level","all","--yes"); ok(r.returncode==0 and (p.record("asr-shim") or {}).get("managedBy")!="ruyi-manager","removed",tail(r) if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
