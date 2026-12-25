"""The graphics card is hidden from the libraries: takes over, recognises, and how slow? The published 0.1.2 beside the published 0.1.3."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,http.client; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
base=Path(EVAL+"profiles/cm13x/no card"); assert not base.exists(); p=Profile(base); p.env.update(HIP_VISIBLE_DEVICES="-1",CUDA_VISIBLE_DEVICES="-1",ROCR_VISIBLE_DEVICES="-1"); p.records.mkdir(parents=True); shutil.copyfile(REAL/"asr-shim.json",p.records/"asr-shim.json")
before=(p.records/"asr-shim.json").read_bytes(); a=p.unpack(OLD); p.run(a,keys="0\n"); r=p.run(a,"install",a/"packages/asr-shim-0.2.3.ruyi.zip"); print("  0.1.2:",tail(r)[-330:]); ok(r.returncode==0,"0.1.2 takes it over, without advice","")
n=p.unpack(NEW); p.run(n,keys="0\n"); r=p.run(n,"install",n/"packages/asr-shim-0.2.4.ruyi.zip"); ok(r.returncode==0 and p.record("asr-shim")["version"]=="0.2.4","0.1.3 takes it over",tail(r)[-300:])
run=p.record("asr-shim")["run"]; wav=(S/"tts/s00.wav").read_bytes(); b="xx1"
r=subprocess.run([run["command"],*[x for x in run["args"]],"doctor"],cwd=run["cwd"],env={**p.env,**run.get("env",{})},capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=300); print("  self-check says:",r.returncode,(r.stdout+r.stderr).strip()[-420:])
q=subprocess.Popen([run["command"],*run["args"]],cwd=run["cwd"],env={**p.env,**run.get("env",{}),"RUYI_ASR_PORT":"19790"},stdin=subprocess.DEVNULL,stderr=open(EVAL+"package/nocard.log","w"),stdout=subprocess.DEVNULL)
try:
    for _ in range(300):
        try: c=http.client.HTTPConnection("127.0.0.1",19790,timeout=5); c.request("GET","/health"); c.getresponse().read(); break
        except OSError: time.sleep(.3)
    body=("--%s\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nqwen3-asr-0.6b\r\n--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n"%(b,b)).encode()+wav+("\r\n--%s--\r\n"%b).encode()
    for k in ("first","second","third"):
        c=http.client.HTTPConnection("127.0.0.1",19790,timeout=900); t=time.time(); c.request("POST","/v1/audio/transcriptions",body,{"Content-Type":"multipart/form-data; boundary="+b}); x=c.getresponse(); d=json.loads(x.read()); print("  ",k,x.status,d.get("text") or d,"%.1f s"%(time.time()-t),flush=True); ok(x.status==200 and "早上好" in (d.get("text") or ""),"recognised on the processor: "+k)
    c=http.client.HTTPConnection("127.0.0.1",19790,timeout=5); c.request("GET","/health"); print("  device",json.loads(c.getresponse().read()).get("device"))
finally: q.terminate(); q.wait(60)
r=p.run(p.root,"uninstall","asr-shim","--level","all","--yes"); ok(r.returncode==0,"removed",tail(r) if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
