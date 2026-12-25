"""As the notes say: 0.1.2 is installed, the new archive is unpacked, its window opened, 1, then each component."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
base=Path(EVAL+"profiles/cm13x/user four"); assert not base.exists(); p=Profile(base); p.records.mkdir(parents=True); shutil.copyfile(REAL/"asr-stream.json",p.records/"asr-stream.json")
a=p.unpack(OLD); p.run(a,keys="0\n")
for c,v in (("asr-stream","0.2.2"),("audio-notes","0.1.2")): r=p.run(a,"install",a/"packages"/("%s-%s.ruyi.zip"%(c,v))); ok(r.returncode==0,"0.1.2 set: "+c)
r=p.run(a,"uninstall","asr-stream","--level","registration"); r=p.run(a,"rollback","asr-stream")
n=p.unpack(NEW); r=p.run(n,keys="1\n2\ny\n1\n3\ny\n0\n"); print("  "+"\n  ".join(l.strip() for l in r.stdout.splitlines() if l.strip())[:3500])
print("  now:",{c:(p.record(c) or {}).get("version") for c in ("asr-shim","asr-stream","audio-notes")}); ok(p.record("asr-stream")["version"]=="0.2.3" and p.record("audio-notes")["version"]=="0.1.3","updated through the menu of the new window")
ok("0.1.3" in (p.root/"组件管理器.cmd").read_text("ascii"),"the kept manager is the new one"); d,s=p.doctor(p.root,"--deep"); ok(d["ok"],"deep check",str(s))
r=p.run(p.root,keys="2\n0\n"); print("  check in the menu:",tail(r)[-500:])
for c in ("audio-notes","asr-stream"): r=p.run(p.root,"uninstall",c,"--level","all","--yes"); ok((p.record(c) or {}).get("managedBy")!="ruyi-manager","removed: "+c)
print("RESULT",len(fails),"failed",fails)
