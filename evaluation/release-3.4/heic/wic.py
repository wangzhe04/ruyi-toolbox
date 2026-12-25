import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import ctypes, struct, sys, time
from ctypes import wintypes as w
class GUID(ctypes.Structure): _fields_=[('a',ctypes.c_uint32),('b',ctypes.c_uint16),('c',ctypes.c_uint16),('d',ctypes.c_uint8*8)]
def g(s):
    import uuid; return GUID.from_buffer_copy(uuid.UUID(s).bytes_le)
ole=ctypes.WinDLL('ole32'); shl=ctypes.WinDLL('shlwapi')
shl.SHCreateMemStream.restype=ctypes.c_void_p; shl.SHCreateMemStream.argtypes=[ctypes.c_char_p,ctypes.c_uint]
def call(p,i,types,*args):
    f=ctypes.WINFUNCTYPE(ctypes.c_long,ctypes.c_void_p,*types)(ctypes.cast(ctypes.cast(p,ctypes.POINTER(ctypes.c_void_p))[0],ctypes.POINTER(ctypes.c_void_p))[i]); return f(p,*args)&0xFFFFFFFF
P=ctypes.c_void_p; U=ctypes.c_uint
def decode(data, meta=()):
    ole.CoInitializeEx(None,0); fac=P(); r=ole.CoCreateInstance(ctypes.byref(g('cacaf262-9370-4615-a13b-9f5539da4c0a')),None,1,ctypes.byref(g('ec5ec8a9-c395-4314-9c77-54d7a935ff70')),ctypes.byref(fac)); assert r==0,hex(r&0xffffffff)
    st=P(shl.SHCreateMemStream(data,len(data))); dec=P(); r=call(fac,4,[P,P,ctypes.c_int,P],st,None,0,ctypes.byref(dec)); 
    if r: return 'decoder '+hex(r)
    n=U(); call(dec,12,[P],ctypes.byref(n)); fr=P(); r=call(dec,13,[U,P],0,ctypes.byref(fr))
    if r: return 'frame '+hex(r)
    W,H=U(),U(); call(fr,3,[P,P],ctypes.byref(W),ctypes.byref(H)); pf=GUID(); call(fr,4,[P],ctypes.byref(pf)); import uuid
    print('frames',n.value,'size',W.value,H.value,'format',uuid.UUID(bytes_le=bytes(pf)))
    q=P(); r=call(fr,8,[P],ctypes.byref(q))
    if not r:
        for name in meta:
            pv=(ctypes.c_uint8*24)(); r=call(q,5,[ctypes.c_wchar_p,P],name,ctypes.byref(pv)); print('  meta',name,hex(r),bytes(pv)[:12].hex() if not r else '')
    conv=P(); call(fac,10,[P],ctypes.byref(conv)); r=call(conv,8,[P,P,ctypes.c_int,P,ctypes.c_double,ctypes.c_int],fr,ctypes.byref(g('6fddc324-4e03-4bfe-b185-3d77768dc90d')),0,None,0.0,0)
    if r: return 'converter '+hex(r)
    stride=W.value*3; buf=ctypes.create_string_buffer(stride*H.value); r=call(conv,7,[P,U,U,P],None,stride,len(buf),ctypes.cast(buf,P))
    if r: return 'pixels '+hex(r)
    from PIL import Image; return Image.frombuffer('RGB',(W.value,H.value),buf,'raw','RGB',0,1)
def turned(d, prop):
    """one more property (irot/imir) for the main picture; the free box after meta pays for the room, so nothing else moves"""
    d=bytearray(d); 
    def find(t,a,b):
        while a+8<=b:
            n=struct.unpack('>I',d[a:a+4])[0]
            if d[a+4:a+8]==t: return a,n
            a+=n
    m,mn=find(b'meta',0,len(d)); ip,ipn=find(b'iprp',m+12,m+mn); co,con=find(b'ipco',ip+8,ip+ipn); ma,man=find(b'ipma',ip+8,ip+ipn); fr,frn=find(b'free',0,len(d)); pit=find(b'pitm',m+12,m+mn)[0]; main=struct.unpack('>H',d[pit+12:pit+14])[0]
    count=0; a=co+8
    while a<co+con: count+=1; a+=struct.unpack('>I',d[a:a+4])[0]
    flags=d[ma+11]; assert not flags&1; assert d[ma+8]==0
    a=ma+16
    for _ in range(struct.unpack('>I',d[ma+12:ma+16])[0]):
        i,k=struct.unpack('>HB',d[a:a+3])
        if i==main: d[a+2]+=1; d[a+3+k:a+3+k]=bytes([0x80|(count+1)]); break
        a+=3+k
    else: raise SystemExit('main not found')
    d[co+con:co+con]=prop; add=len(prop)
    for at,more in ((ma+add,1),(co,add),(ip,add+1),(m,add+1)): d[at:at+4]=struct.pack('>I',struct.unpack('>I',d[at:at+4])[0]+more)
    f=fr+add+1; d[f:f+4]=struct.pack('>I',frn-add-1); del d[f+8:f+8+add+1]; return bytes(d)
if __name__=='__main__':
    d=open(EVAL+'page.heic','rb').read(); M=['System.Photo.Orientation','/ifd/{ushort=274}','/heifProps/{ushort=2}','/heifProps/{ushort=1}']
    for name,x in [('plain',d)]+[('irot%d'%a,turned(d,struct.pack('>I4sB',9,b'irot',a))) for a in(1,2,3)]+[('imir%d'%a,turned(d,struct.pack('>I4sB',9,b'imir',a))) for a in(0,1)]:
        assert len(x)==len(d); t=time.time(); im=decode(x,M); print(name,im if isinstance(im,str) else im.size,'%.2f s'%(time.time()-t))
        if not isinstance(im,str): im.resize((im.width//4,im.height//4)).save(EVAL+'heic/%s.png'%name)
    print('broken',decode(d[:200000]),decode(d[:600]),decode(b'\0\0\0\x18ftypheic'+bytes(400)))
