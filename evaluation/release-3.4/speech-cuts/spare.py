# a recording of up to an hour: number of pieces and quality of the cuts, with the real function
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys; sys.argv=["x"]; exec(open(EVAL+"sim.py",encoding="utf-8").read().split("F=3200")[0])
sys.path.insert(0,SRC+"/asr-shim"); from ruyi_asr_shim.qwen_backend import _split
import time
for snr in (99,5):
    parts=[make(s,snr,[.1,.25,.4,.9]) for s in range(12)]; X=np.concatenate([a for a,_ in parts]); C=np.concatenate([c for _,c in parts]); X=np.concatenate([X]*3); C=np.concatenate([C]*3)
    for minutes in (10,30,45,50,55,58,59.7,60):
        n=int(minutes*60*SR); x,c=X[:n],C[:n]; t=time.time(); p=_split(x,L); t=time.time()-t; q=np.cumsum([len(a) for a in p])[:-1]; hit=np.mean([np.sqrt(np.mean(c[k-800:k+800]**2))<.004 for k in q])
        print("%4s dB %5.1f min %3d pieces, %3.0f %% of the cuts in silence, %.2f s"%("-" if snr>90 else snr,len(x)/SR/60,len(p),100*hit,t))
