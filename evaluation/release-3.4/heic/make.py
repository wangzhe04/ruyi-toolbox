import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.path.insert(0,EVAL+'heic')
from wic import *; from PIL import Image
def encode(im, path):
    ole.CoInitializeEx(None,0); fac=P(); ole.CoCreateInstance(ctypes.byref(g('cacaf262-9370-4615-a13b-9f5539da4c0a')),None,1,ctypes.byref(g('ec5ec8a9-c395-4314-9c77-54d7a935ff70')),ctypes.byref(fac))
    st=P(); print(hex(call(fac,14,[P],ctypes.byref(st))),hex(call(st,15,[ctypes.c_wchar_p,ctypes.c_uint32],path,0x40000000)))
    enc=P(); print(hex(call(fac,8,[P,P,P],ctypes.byref(g('e1e62521-6787-405b-a339-500715b5763f')),None,ctypes.byref(enc)))); print(hex(call(enc,3,[P,ctypes.c_int],st,2)))
    fr=P(); bag=P(); print(hex(call(enc,10,[P,P],ctypes.byref(fr),ctypes.byref(bag))),hex(call(fr,3,[P],bag)),hex(call(fr,4,[U,U],*im.size)))
    pf=g('6fddc324-4e03-4bfe-b185-3d77768dc90f'); call(fr,6,[P],ctypes.byref(pf)); import uuid; print('wants',uuid.UUID(bytes_le=bytes(pf))); b=im.convert('RGBA').tobytes('raw','BGRA'); s=im.width*4
    print(hex(call(fr,10,[U,U,U,ctypes.c_char_p],im.height,s,len(b),b)),hex(call(fr,12,[])),hex(call(enc,11,[]))); 
    for o in (fr,bag,enc,st): call(o,2,[])
im=Image.new('RGB',(96,64),'white'); im.paste('red',(0,0,48,32)); im.paste('blue',(48,32,96,64)); encode(im,EVAL.replace('/','\\')+'heic\\small.heic')
d=open(EVAL+'heic/small.heic','rb').read(); print(len(d)); x=decode(d); print(x if isinstance(x,str) else [x.getpixel(p) for p in((10,10),(80,10),(10,50),(80,50))])
y=decode(turned(d,struct.pack('>I4sB',9,b'irot',1))); print(y if isinstance(y,str) else (y.size,[y.getpixel(p) for p in((10,10),(50,10),(10,80),(50,80))]))
import base64,zlib; print(len(base64.b85encode(zlib.compress(d,9))))
