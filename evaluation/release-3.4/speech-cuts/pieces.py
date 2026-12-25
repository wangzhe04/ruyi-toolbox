import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,time,wave
import numpy as np
sys.argv=["x"]; sys.stdout.reconfigure(encoding="utf-8",line_buffering=True); sys.path.insert(0,EVAL+".")
from measure import RULES,q,AudioBuffer,SR,R
M=os.environ["RUYI_ASR_MODELS_ROOT"]; b=q.Qwen3AsrBackend("Qwen/Qwen3-ASR-0.6B-hf",model_dir=os.path.join(M,"Qwen3-ASR-0.6B-hf")); b.load()
w=wave.open(R+"meet25.wav"); x=np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)/32768
for rule in ("blind28","q10_25"):
    for again in (1,2):
        ts=[]
        for c in RULES[rule](x,28*SR): t=time.time(); text,_=b._transcribe_one(c,None,None); ts.append((round(len(c)/SR,1),round(time.time()-t,1),len(text)))
        print(rule,again,"%.1f s"%sum(t[1] for t in ts),ts)
