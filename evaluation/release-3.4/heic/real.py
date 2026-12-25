# the real reader on the HEIC page: plain, turned, and against the lossless page it was made from
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,io,time,struct; sys.path[:0]=[SRC+'/scan-text']
M=MODELS+'PP-OCRv6_small_'; os.environ.update(RUYI_SCAN_TEXT_DETECT=M+'det_onnx',RUYI_SCAN_TEXT_READ=M+'rec_onnx')
from ruyi_scan_text import see,pages; from ruyi_scan_text.lines import arrange; from tests.heic import turned
eyes=see.make(); d=open(EVAL+'page.heic','rb').read()
def text(im): return '\n'.join(l['text'] for l in arrange(eyes.page(im)))
one=None
for name,x in (('plain',d),('irot1',turned(d,b'irot',1)),('irot3',turned(d,b'irot',3))):
    t=time.time(); im=pages.open_pages(io.BytesIO(x)).page(1); r=text(im); one=one or r; print(name,im.size,'%.1f s'%(time.time()-t),len(r),r==one)
print(one[:300])
