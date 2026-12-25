"""The trial package 0.1.4 in an invented profile with a Chinese name, network blocked: update of Scan text from the published 0.1.3, a searchable PDF with the installed component, back and forward again."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.argv=["x"]; src=open(EVAL+"package/realrun.py",encoding="utf-8").read(); exec(src.split("SHIM=")[0])
from PIL import Image
OLD13=Path(EVAL+"out/toolbox-3.3/RuyiToolbox-0.1.3-Windows-x64.zip"); NEW14=Path(EVAL+"out/toolbox-3.4-trial/RuyiToolbox-0.1.4-Windows-x64.zip"); FULL=Path(EVAL+"package/full/scan-text-0.1.0-with-models.ruyi.zip")
base=Path(EVAL+"profiles/st14/李 四"); assert not base.exists(),"start with an empty place"; p=Profile(base); a=p.unpack(OLD13); p.run(a,keys="0\n"); r=p.run(a,"install",FULL); ok(r.returncode==0 and p.record("scan-text")["version"]=="0.1.0","0.1.3 with scan-text 0.1.0 is there",tail(r)[-200:] if r.returncode else "")
b=p.unpack(NEW14); r=p.run(b,keys="0\n"); ok((p.root/"组件管理器.cmd").is_file() and "0.1.4" in "".join(q.read_text("utf-8") for q in (p.root/"manager").rglob("__init__.py")),"the window of 0.1.4 opens and takes the place of 0.1.3"); r=p.run(b,"install",b/"packages/scan-text-0.2.0.ruyi.zip"); x=p.record("scan-text"); ok(r.returncode==0 and x["version"]=="0.2.0","updated to 0.2.0 without network, with the models that were there",tail(r)[-300:])
d,s=p.doctor(p.root,"--deep"); ok(d["ok"],"deep check",str(s)[:300])
sys.path.insert(0,str(S)); from mcp1 import Client
I=sorted(Path(EVAL+"tb33/scan/img200").glob("*.png")); f=base/"合同 一.pdf"; ims=[Image.open(q).convert("RGB") for q in I[8:10]]; ims[0].save(f,save_all=True,append_images=ims[1:],resolution=200); shutil.copyfile(EVAL+"page.heic",base/"照片.heic")
run=x["run"]; c=Client([run["command"],*run["args"]],{**p.env,**run["env"]}); t=time.time(); r=c.tool("scan_read",paths=[str(f),str(base/"照片.heic")],searchablePdf=True)
while r.get("state") in("queued","running"): r=c.tool("scan_status",id=r["id"],waitSeconds=5)
copies=sorted((p.root/"work").rglob("searchable-*.pdf")); ok(r["state"]=="done" and len(copies)==2,"a PDF and a HEIC photo, two searchable copies, %.1f s"%(time.time()-t),str([ (q["file"],q["state"]) for q in r.get("documents",[])]))
import pypdfium2; doc=pypdfium2.PdfDocument(str(copies[0])); words=doc[0].get_textpage().get_text_range(); doc.close(); ok(len(words)>200,"the words can be found in the copy",words[:40].replace("\r\n"," "))
r=c.tool("scan_read",paths=[str(I[0])],temporary=True); i=r["id"]
while r.get("state") in("queued","running"): r=c.tool("scan_status",id=i,waitSeconds=5)
text=c.tool("scan_text",id=i)["text"]; ok(len(text)>50 and not list((p.root/"work").rglob(i)),"a temporary result is gone once it was read"); c.p.stdin.close(); time.sleep(1)
r=p.run(p.root,"rollback","scan-text"); ok(p.record("scan-text")["version"]=="0.1.0","back to 0.1.0",tail(r)[-200:] if r.returncode else ""); r=p.run(p.root,"rollback","scan-text"); ok(p.record("scan-text")["version"]=="0.2.0","forward again to 0.2.0",tail(r)[-200:] if r.returncode else "")
print("RESULT",len(fails),"failed",fails)
