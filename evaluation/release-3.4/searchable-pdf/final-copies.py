# the corrected copy with the real reader: office pages, HEIC, a 600 dpi scan, a page with an e-signature header. How many lines are found again, how the page looks.
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,io,time; sys.path[:0]=[SRC+'/scan-text']; sys.stdout.reconfigure(encoding='utf-8')
M=MODELS+'PP-OCRv6_small_'; os.environ.update(RUYI_SCAN_TEXT_DETECT=M+'det_onnx',RUYI_SCAN_TEXT_READ=M+'rec_onnx')
from pathlib import Path; from PIL import Image; import pypdfium2 as pdfium
from ruyi_scan_text import see,searchable as s; from ruyi_scan_text.lines import arrange; from ruyi_scan_text.pages import open_pages
eyes=see.make(); I=Path(EVAL+'tb33/scan/img200'); out=Path(EVAL+'look')
def row(src,n=1):
    b=open_pages(src); im=b.page(n); f=eyes.page(im); b.close(); return {'page':n,'size':list(im.size),'turned':f['turned'],'tilt':round(f['tilt'],1),'lines':arrange(f)}
def go(name,src):
    t=time.time(); r=row(src); a=time.time(); o=out/(name+'.pdf')
    try: made=s.make(src,[r],o); s.check(src,o,[r],made)
    except s.CopyProblem as e: print(name,'REFUSED',e); return
    d=pdfium.PdfDocument(o); text=''.join(d[0].get_textpage().get_text_range().split()); size=[round(v) for v in d[0].get_size()]; d.close()
    miss=[l['text'] for l in r['lines'] if ''.join(s.clean(l['text']).split()) not in text]
    print(name,'read %.1f s, copy %.1f s'%(a-t,time.time()-a),'lines',len(r['lines']),'missing',len(miss),miss[:3],'page',size,'%.0f KB -> %.0f KB'%(len(src.getvalue())/1024,o.stat().st_size/1024))
def pdf(im,dpi=200,**k): b=io.BytesIO(); im.convert('RGB').save(b,'PDF',resolution=dpi,**k); return b
for n in ('columns-02','merged_table-03','mixed-04','skew-05'):
    im=Image.open(I/(n+'.png')); go(n,pdf(im))
go('heic',io.BytesIO(open(EVAL+'page.heic','rb').read()))
im=Image.open(I/'text-02.png').convert('L'); big=im.resize((im.width*3,im.height*3),Image.BICUBIC)
b=io.BytesIO(); big.point(lambda v:255*(v>140)).convert('1').save(b,'TIFF',compression='group4',dpi=(600,600)); go('600dpi-bw',b)
b=io.BytesIO(); big.convert('RGB').save(b,'JPEG',quality=85,dpi=(600,600)); go('600dpi-jpeg',b)
