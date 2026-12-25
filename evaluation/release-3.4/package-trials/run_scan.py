"""scan-text 0.1.0 out of the finished 0.1.3 archive, in an invented profile with a Chinese name, network blocked; then through the code of Ruyi 3.3."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
from PIL import Image
FULL=Path(EVAL+"package/full/scan-text-0.1.0-with-models.ruyi.zip"); WB=WORKBENCH+""
base=Path(EVAL+"profiles/st13/李 四"); assert not base.exists(); p=Profile(base); n=p.unpack(NEW); r=p.run(n,keys="0\n"); ok(r.returncode==0 and (p.root/"组件管理器.cmd").is_file(),"the window opens")
r=p.run(n,keys="1\n4\nn\n0\n"); print("  menu: "+" | ".join(l.strip() for l in r.stdout.splitlines() if any(k in l for k in ("扫描件识字","交给它的内容","你的文字","许可","占用")))[:900])
PUB=n/"packages/scan-text-0.1.0.ruyi.zip"; r=p.run(n,"install",PUB); ok(r.returncode!=0 and "缺少模型" in r.stdout+r.stderr and p.record("scan-text") is None,"without models and network it says what is missing, nothing registered",tail(r)[-200:])
r=p.run(n,"install",FULL); ok(r.returncode==0,"installed with models",tail(r) if r.returncode else ""); r=p.run(p.root,"uninstall","scan-text","--level","registration"); ok(p.record("scan-text") is None,"switched off"); 
r=p.run(n,"install",PUB); x=p.record("scan-text"); ok(r.returncode==0 and x and x["version"]=="0.1.0" and x.get("sendsOut") is False and x.get("storesText") is not False,"the published package takes the models that are there",tail(r)[-200:]); print("  ",json.dumps({k:v for k,v in x.items() if k not in("licences","hyperlink")},ensure_ascii=False)[:700])
r=p.run(p.root,"update"); print("  update:",tail(r)[-200:]); d,s=p.doctor(p.root,"--deep"); ok(d["ok"],"deep check",str(s))
print("  installed size: %.0f MB"%(sum(f.stat().st_size for f in (p.root/"components/scan-text").rglob("*") if f.is_file())/1e6))
sys.path.insert(0,str(S)); from mcp1 import Client
run=x["run"]; c=Client([run["command"],*run["args"]],{**p.env,**run["env"]}); f=next(Path(EVAL+"tb33/out").glob("扫描 试-*/合同 一.pdf")); I=sorted(Path(EVAL+"tb33/scan/img200").glob("*.png")); photo=base/"照片 二.png"; shutil.copyfile(I[8],photo)
t=time.time(); r=c.tool("scan_read",paths=[str(f),str(base/"没有.pdf"),str(photo)])
while r.get("state") in("queued","running"): r=c.tool("scan_status",id=r["id"],waitSeconds=5)
print("  ",r.get("state"),r.get("result"),"%.1f s"%(time.time()-t),[(q["file"],q["state"]) for q in r.get("documents",[])]); text=c.tool("scan_text",id=r["id"])["text"]
ok(r["state"]=="done" and [q["state"] for q in r["documents"]]==["done","failed","done"] and "37,143.20" in text,"three files in one call, the missing one is named, the figure is right",r["documents"][1].get("error")); c.p.stdin.close(); time.sleep(1)
ims=[Image.open(q).convert("RGB") for q in I]; short,long_=base/"短.pdf",base/"长.pdf"; ims[8].save(short,save_all=True,append_images=ims[9:10],resolution=200); ims[0].save(long_,save_all=True,append_images=ims[1:],resolution=200)
env={k:v for k,v in os.environ.items() if k not in("HTTP_PROXY","HTTPS_PROXY")}; env["RUYI_BUNDLED_PYTHON"]=EVAL+"tb33/wb/pkg/mcp/ai-computer-control/python_embed/python.exe"
def wb(what,*a):
    q=subprocess.run(["node",*a],capture_output=True,text=True,encoding="utf-8",errors="replace",env=env,cwd=WB,timeout=900); out=q.stdout+q.stderr; print("  -- "+what); print("\n".join("  "+l[:330] for l in out.splitlines() if l.strip())[-5000:]); return out
o=wb("Ruyi 3.3, the real tools",SRC+"/scan-text/scripts/verify-workbench.cjs",WB,str(p.records.parent),str(short),str(long_)); ok("FAIL" not in o and "PASS" in o,"the code of Ruyi 3.3 uses it")
o=wb("Ruyi 3.3 with privacy protection",EVAL+"tb33/scan/protect.cjs",WB,str(p.records.parent),str(short)); ok('protection enhanced' in o and '"state":"done"' in o and "ERR" not in o,"with privacy protection on as well")
o=wb("Ruyi 3.3, the new hints",EVAL+"package/hints33.cjs",WB,str(p.records.parent),str(short)); ok("READ Pages 1-2 have no text" in o and "SEARCH Most likely scans: 1" in o and o.count("scan_read")>=2,"reading and searching a scan name the component")
r=p.run(p.root,"uninstall","scan-text","--level","registration"); ok(p.record("scan-text") is None,"switched off"); r=p.run(p.root,"rollback","scan-text"); ok(p.record("scan-text") is not None,"switched on again",tail(r) if r.returncode else "")
r=p.run(p.root,"uninstall","scan-text","--level","program"); left=list((p.root/"work").rglob("text.txt")); ok(p.record("scan-text") is None and left,"program removed, the text is still there",str(len(left)))
r=p.run(n,"install",FULL); r=p.run(p.root,"uninstall","scan-text","--level","all","--yes"); ok(p.record("scan-text") is None and not list((p.root/"work").rglob("text.txt")),"removed completely",tail(r) if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
