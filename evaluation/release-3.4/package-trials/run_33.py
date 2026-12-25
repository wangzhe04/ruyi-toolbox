"""The two recognisers of the final archive through the code of Ruyi 3.3 (int/3.3, 50345814a), privacy protection on."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; which=sys.argv[1]; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0].replace("work/ruyi321.js","work/ruyi33.js"))
v={"asr-stream":"0.2.3","asr-shim":"0.2.4"}[which]; base=Path(EVAL+"profiles/cm13y/"+which); assert not base.exists(); p=Profile(base); p.records.mkdir(parents=True); shutil.copyfile(REAL/(which+".json"),p.records/(which+".json"))
n=p.unpack(NEW); r=p.run(n,"install",n/"packages"/("%s-%s.ruyi.zip"%(which,v))); ok(r.returncode==0 and p.record(which)["version"]==v,"installed "+which,tail(r) if r.returncode else "")
if which=="asr-stream": out=ruyi(p,which,"sensevoice-small","zipformer-bilingual-zh-en",str(S/"tts/s00.wav")); ok("CLIP 200" in out and "LIVE 200" in out,"a clip and live under protection, Ruyi 3.3")
else: out=ruyi(p,which,"qwen3-asr-0.6b","-",str(S/"tts/s00.wav")); ok("CLIP 200" in out,"a clip under protection, Ruyi 3.3")
time.sleep(3); r=p.run(n,"uninstall",which,"--level","all","--yes"); ok((p.record(which) or {}).get("managedBy")!="ruyi-manager","removed",tail(r) if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
