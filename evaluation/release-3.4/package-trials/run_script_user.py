import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; a=sys.argv; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
import itertools
base=Path(EVAL+"profiles/cm13x/user two"); assert not base.exists()
p=Profile(base); p.records.mkdir(parents=True)
for c in ("asr-stream","asr-shim"): shutil.copyfile(REAL/(c+".json"),p.records/(c+".json"))
n=p.unpack(NEW)
print("== installed by script before, straight to 0.1.3, through the menu")
# the packages in the order the menu shows them: choose 1, then each one, answer y
r=p.run(n,keys="1\n1\ny\ny\n1\n2\ny\ny\n1\n3\ny\ny\n0\n"); lines=[l.strip() for l in r.stdout.splitlines()]; print("  "+"\n  ".join(l for l in lines if any(k in l for k in ("完成","没有","交给它","占用","显卡","→","  1 ","2 asr","asr-","长录音","识别"))) [:2500])
want={"asr-stream":"0.2.3","audio-notes":"0.1.3","asr-shim":"0.2.4"}
for c,v in want.items(): x=p.record(c); ok(bool(x) and x["version"]==v and x.get("sendsOut") is False,"%s %s, says nothing leaves"%(c,v),str(x and x["version"]))
d,s=p.doctor(p.root,"--deep"); ok(d["ok"],"deep check",str(s))
out=ruyi(p,"asr-stream","sensevoice-small","zipformer-bilingual-zh-en",str(S/"tts/s00.wav")); ok("CLIP 200" in out and "LIVE 200" in out,"asr-stream 0.2.2 under protection: a clip and live")
out=ruyi(p,"asr-shim","qwen3-asr-0.6b","-",str(S/"tts/s00.wav")); ok("CLIP 200" in out,"asr-shim 0.2.3 under protection: a clip")
for c in want: r=p.run(p.root,"uninstall",c,"--level","all","--yes"); ok(p.record(c) is None or p.record(c).get("managedBy")!="ruyi-manager","removed: "+c,tail(r) if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
