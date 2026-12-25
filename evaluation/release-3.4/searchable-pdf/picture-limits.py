import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,io; sys.path[:0]=[SRC+'/scan-text']
import numpy as np; from pathlib import Path; from PIL import Image,ImageDraw,ImageFont; import pypdfium2 as pdfium
from ruyi_scan_text import searchable as s; from ruyi_scan_text.pages import open_pages
I=Path(EVAL+'tb33/scan/img200'); out=Path(EVAL+'look/rough.pdf'); rng=np.random.default_rng(1)
page=Image.open(I/'text-01.png').convert('RGB'); other=Image.open(I/'text-02.png').convert('RGB').resize(page.size)
def crop(w,h): return page.crop((330,300,330+w,300+h))
painted=page.copy(); ImageDraw.Draw(painted).rectangle([200,560,1500,600],fill='white')
checker=Image.fromarray(((np.indices((1200,900)).sum(0)%2)*255).astype('uint8')); noise=Image.fromarray(rng.integers(0,256,(1400,1000),dtype='uint8'))
half=Image.open(I/'scan-01.png').convert('L').convert('1'); dark=Image.eval(page,lambda v:255-v).resize((700,5000)); big=page.resize((page.width*2,page.height*2),Image.BICUBIC)
H={'text':page,'crop60x20':crop(60,20),'80x24':crop(80,24),'100x30':crop(100,30),'150x40':crop(150,40),'164x184':crop(164,184),'200x50':crop(200,50),'300x900':crop(300,900),'checker':checker,'noise':noise,'half':half,'dark-long':dark,'big':big,'scan':Image.open(I/'scan-02.png').convert('RGB'),'grey16':page.convert('L')}
def pdf_of(im,kind='PNG',**k):
    b=io.BytesIO(); im.save(b,kind,**k); row={'page':1,'size':list(im.size),'turned':0,'tilt':0,'lines':[{'text':'x','box':[.1,.1,.2,.2]}]}; s.make(b,[row],out); return b
def measure(src,look,cells,per):
    d=pdfium.PdfDocument(out); p=d[0]; two=p.render(scale=look/max(p.get_size())).to_pil().convert('RGB'); d.close()
    b=open_pages(src); one=b.page(1,look*look,True); b.close()
    n=max(2,min(cells,max(one.size)//per)); r=[max(1,round(v*n/max(one.size))) for v in one.size]
    a,b=(np.asarray(im.resize(r,Image.BOX)).astype(int) for im in (one,two)); x=abs(a-b); return x.max(),x.mean()
for look,cells,per in ((700,48,8),(1400,96,8),(1400,160,8),(1400,200,8)):
    print(look,cells,per)
    line=[]
    for name,im in H.items():
        for kind,k in (('PNG',{}),('JPEG',{'quality':80})):
            if kind=='JPEG' and im.mode=='1': continue
            src=pdf_of(im,kind,**k); m=measure(src,look,cells,per); line.append((name+' '+kind,m[0],round(m[1],1)))
    print('  honest worst:',sorted(line,key=lambda t:-t[1])[:6])
    for name,im in (('other page',other),('one line painted over',painted),('upside down',page.rotate(180)),('one word',(lambda q:(ImageDraw.Draw(q).rectangle([600,560,720,600],fill='white'),q)[1])(page.copy()))):
        pdf_of(page); b=io.BytesIO(); im.save(b,'PNG'); m=measure(b,look,cells,per); print('  wrong:',name,m[0],round(m[1],1))
