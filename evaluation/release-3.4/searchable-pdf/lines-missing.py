"""Real recognition → searchable copy. Office pages of another agent (clean, scanned, photo-like), as PDF; and some of them turned, tilted, as pictures."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,time,io,random; sys.path.insert(0,SRC+"/scan-text"); sys.stdout.reconfigure(encoding="utf-8",line_buffering=True)
from pathlib import Path
from PIL import Image
from ruyi_scan_text import searchable as s
from ruyi_scan_text.see import make as eyes
from ruyi_scan_text.lines import arrange
from ruyi_scan_text.pages import open_pages
import pypdfium2 as p
D=Path(EVAL+"pdf/real"); D.mkdir(exist_ok=True); I=sorted(Path(EVAL+"tb33/blind-tables/images").glob("*.png")); R=random.Random(5); pick=R.sample(I,int(sys.argv[1])); e=eyes()
def run(name,src):
    book=open_pages(src); rows=[]; t=time.time()
    for n in range(1,book.count+1):
        im=book.page(n); f=e.page(im); rows.append({"page":n,"size":list(im.size),"turned":f["turned"],"tilt":round(f["tilt"],1),"lines":arrange(f)})
    book.close(); t1=time.time()-t; out=D/(name+".pdf"); t=time.time()
    try: m=s.make(src,rows,out); t2=time.time()-t; t=time.time(); s.check(src,out,rows,m); print("%-22s %2d pages, turned %s tilt %s, read %.1f s, copy %.2f s, check %.2f s, %d → %d KB, %d words"%(name,len(rows),sorted({r["turned"] for r in rows}),sorted({r["tilt"] for r in rows})[:4],t1,t2,time.time()-t,src.seek(0,2)//1024,out.stat().st_size//1024,sum(len(l["text"]) for r in rows for l in r["lines"])))
    except s.CopyProblem as x: print("%-22s REFUSED %s"%(name,x))
    # every line found where it stands?
    if out.exists():
        d=p.PdfDocument(out); bad=n=0
        for r in rows:
            page=d[r["page"]-1]; have="".join(page.get_textpage().get_text_range().split())
            for l in r["lines"]:
                w="".join(s.clean(l["text"]).split()); n+=bool(w); bad+=bool(w) and w not in have
        print("   lines not found as a whole: %d of %d"%(bad,n)); d.close()
ims=[Image.open(q).convert("RGB") for q in pick]; b=io.BytesIO(); ims[0].save(b,"PDF",save_all=True,append_images=ims[1:],resolution=200); run("office",b)
for i,(a,name) in enumerate(((90,"left"),(180,"upside down"),(270,"right"),(5,"5 degrees"),(-9,"minus 9"))):
    b=io.BytesIO(); x=ims[i%len(ims)].rotate(a,expand=True,fillcolor="white",resample=Image.BICUBIC); x.save(b,"PDF" if i%2 else "JPEG",**({"resolution":200} if i%2 else {"quality":90})); run(name,b)
