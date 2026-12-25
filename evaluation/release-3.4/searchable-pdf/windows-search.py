import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import ctypes,sys
from ctypes import POINTER,byref,c_void_p,c_uint
import uuid; sys.stdout.reconfigure(encoding="utf-8"); exec(open(EVAL+"pdf/ifilter.py",encoding="utf-8").read().split("for path in")[0])
G=lambda s:(ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID(s).bytes_le); sh=ctypes.OleDLL("shlwapi")
for path in sys.argv[1:]:
    f=c_void_p(); ole.CoCreateInstance(G("6C337B26-3E38-4F98-813B-FBA18BAB64F5"),None,1,G("89BCB740-6119-101A-BCB7-00DD010655AF"),byref(f))
    st=c_void_p(); sh.SHCreateStreamOnFileEx(ctypes.c_wchar_p(path),0x20,0,0,None,byref(st)); i=c_void_p()
    hr=call(f,0,(c_void_p,POINTER(c_void_p)),ctypes.byref(G("b824b49d-22ac-4161-ac8a-9916e8fa3f7f")),byref(i)); print("IInitializeWithStream %08x"%(hr&0xffffffff)); print("init %08x"%(call(i,3,(c_void_p,c_uint),st,0x20)&0xffffffff))
    fl=c_uint(); call(f,3,(c_uint,c_uint,c_void_p,POINTER(c_uint)),0x1f,0,None,byref(fl)); out=""
    for _ in range(3000):
        c=CHUNK(); hr=call(f,4,(POINTER(CHUNK),),byref(c))
        if hr: break
        if c.flags&1:
            while True:
                n=c_uint(4000); b=ctypes.create_unicode_buffer(4001); hr=call(f,5,(POINTER(c_uint),ctypes.c_wchar_p),byref(n),b)
                if hr&0x80000000 or not n.value: break
                out+=b.value[:n.value]
    print("Windows filter:",len(out),repr(out[:200]))
