"""No way out of the computer: what the screen says when a model has to be downloaded."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
base=Path(EVAL+"profiles/cm13x/no way"); assert not base.exists(); p=Profile(base); n=p.unpack(NEW); f=n/"packages/audio-notes-0.1.3.ruyi.zip"
r=p.run(n,"install",f,"--online"); print("  online:",tail(r)); ok(r.returncode==1 and "能不能上网" in r.stdout+r.stderr and p.record("audio-notes") is None and "没有回应，改从 modelscope.cn" in r.stdout,"both sites silent: said, nothing registered")
r=p.run(n,"install",f,"--online","--from","hf-mirror.com"); print("  mirror first:",tail(r)); ok(r.stdout.find("hf-mirror.com 没有回应")>=0,"the mirror is asked first")
r=p.run(n,"install",f,"--online","--from","mirror"); print("  odd name:",tail(r)); ok(r.returncode==1 and "看不懂" in r.stderr+r.stdout,"a name it does not know is refused")
r=p.run(n,keys="1\n3\ny\ny\n\n0\n"); print("  menu:","\n  ".join(l for l in r.stdout.splitlines() if "哪里" in l or "没有回应" in l or "没有做成" in l or "镜像" in l)[:900])
print("RESULT",len(fails),"failed",fails)
