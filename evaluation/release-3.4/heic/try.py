import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,time,io; sys.path[:0]=[SRC+'/scan-text',EVAL+'heic']
from ruyi_scan_text import photo,pages; from wic import turned; import struct
for f in ('small','../page'):
    d=open(EVAL+'heic/%s.heic'%f,'rb').read(); t=time.time(); b=pages.open_pages(io.BytesIO(d)); a=time.time(); im=b.page(1); print(f,b.count,'open %.3f'%(a-t),'page %.3f'%(time.time()-a),im.size,im.getpixel((10,10)))
t=time.time(); im=photo.picture(d,1,400000); print(im.size,'%.2f'%(time.time()-t)); im.save(EVAL+'heic/scaled.png')
import ctypes,os
k=ctypes.WinDLL('kernel32')
def mem():
    class C(ctypes.Structure): _fields_=[('cb',ctypes.c_uint32),('pf',ctypes.c_uint32)]+[(n,ctypes.c_size_t) for n in 'abcdefgh']
    c=C(); c.cb=ctypes.sizeof(c); k.K32GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(c),c.cb); return c.g>>20
for i in range(6): photo.picture(d,1,16_000_000); print(mem(),end=' ')
