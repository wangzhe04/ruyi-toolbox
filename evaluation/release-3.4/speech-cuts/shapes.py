"""Does a new length cost time? python shapes.py <0 = as it is | seconds to fill up to>"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,time,wave,glob
import numpy as np
sys.stdout.reconfigure(encoding="utf-8",line_buffering=True)
from ruyi_asr_shim import qwen_backend as q
from ruyi_asr_shim.audio import AudioBuffer
SR=16000; grid=float(sys.argv[1]); M=os.environ["RUYI_ASR_MODELS_ROOT"]; S=EVAL+"scratch/tts/"
b=q.Qwen3AsrBackend("Qwen/Qwen3-ASR-0.6B-hf",model_dir=os.path.join(M,"Qwen3-ASR-0.6B-hf")); b.load()
def fill(x): 
    if not grid: return x
    n=int(np.ceil(len(x)/(grid*SR))*grid*SR); return np.concatenate([x,np.zeros(n-len(x),np.float32)])
ts=[]
for i in list(range(0,14))+[0,3]:
    w=wave.open(S+"s%02d.wav"%i); x=np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)/32768; t=time.time(); r=b.transcribe(AudioBuffer(fill(x),SR),None,None); ts.append(time.time()-t); print("s%02d %5.2f s sound, %6.2f s work  %s"%(i,len(x)/SR,ts[-1],r["text"][:24]))
print("grid",grid,"first %.1f, middle of the others %.2f, sum %.1f"%(ts[0],sorted(ts[1:14])[6],sum(ts)))
