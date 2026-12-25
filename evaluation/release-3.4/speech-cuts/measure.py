"""Same model, same recordings, different places to cut. python measure.py <model 0.6b|1.7b> <out.json> <rule,rule> <file,file>"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,re,json,time,wave
import numpy as np
sys.stdout.reconfigure(encoding="utf-8",line_buffering=True)
from ruyi_asr_shim import qwen_backend as q
from ruyi_asr_shim.audio import AudioBuffer
R=EVAL+"rec/"; SR=16000; ORIGINAL=q._split
def blind(x,m): return [x[i:i+m] for i in range(0,len(x),m)] if len(x)>m else [x]
def quiet(low,high,how):
    def f(x,_m):
        out=[]; hop=160
        while len(x)>high*SR:
            a,b=int(low*SR),min(int(high*SR),len(x)-5*SR); p=np.asarray(x[a:b],np.float32); e=np.add.reduceat(p*p,np.arange(0,len(p)-hop+1,hop)); e=np.convolve(e,np.ones(20),"valid")
            i=int(np.argmin(e)) if how=="first" else int(np.flatnonzero(e<=max(e.min()*how,1e-9))[-1])
            c=a+(i+10)*hop; out.append(x[:c]); x=x[c:]
        return out+[x]
    return f
RULES={"blind28":blind,"q10_25":quiet(10,25,"first"),"q10_28":quiet(10,28,"first"),"q10_28x2":quiet(10,28,2),"q14_28x2":quiet(14,28,2),"q18_28x2":quiet(18,28,2),"new":None}
def norm(s): return re.sub(r"[^\u4e00-\u9fffa-z0-9' ]","",s.lower().replace("-"," "))
def units(s): return re.findall(r"[\u4e00-\u9fff0-9]|[a-z']+",norm(s))      # characters for Chinese, words for English
def ops(a,b):
    """(wrong, missing, extra) of b against a."""
    A,B=units(a),units(b); D=np.zeros((len(A)+1,len(B)+1),np.int32); D[:,0]=range(len(A)+1); D[0,:]=range(len(B)+1)
    for i in range(1,len(A)+1):
        row=D[i-1]; prev=i
        for j in range(1,len(B)+1):
            v=min(row[j]+1,prev+1,row[j-1]+(A[i-1]!=B[j-1])); D[i,j]=v; prev=v
    i,j,s,d,n=len(A),len(B),0,0,0
    while i or j:
        if i and j and D[i,j]==D[i-1,j-1]+(A[i-1]!=B[j-1]): s+=A[i-1]!=B[j-1]; i-=1; j-=1
        elif i and D[i,j]==D[i-1,j]+1: d+=1; i-=1
        else: n+=1; j-=1
    return int(s),d,n,len(A)
if __name__=="__main__":
    size,out,rules,files=sys.argv[1:5]; M=os.environ["RUYI_ASR_MODELS_ROOT"]; name={"0.6b":"Qwen3-ASR-0.6B-hf","1.7b":"Qwen3-ASR-1.7B-hf"}[size]
    b=q.Qwen3AsrBackend("Qwen/"+name,model_dir=os.path.join(M,name)); t=time.time(); b.load(); print("loaded on",b.device,"%.0f s"%(time.time()-t),"window",b._window_sec)
    done=json.load(open(out,encoding="utf-8")) if os.path.exists(out) else {}
    x0=np.zeros(SR*3,np.float32); b.transcribe(AudioBuffer(x0,SR),None,None)
    for f in files.split(","):
        w=wave.open(R+f+".wav"); x=np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)/32768; ref=open(R+f+".wav.txt",encoding="utf-8").read(); pcm=AudioBuffer(x,SR)
        for r in rules.split(","):
            if f+"|"+r in done: continue
            q._split=RULES[r] or ORIGINAL; t=time.time(); res=b.transcribe(pcm,None,None); s=time.time()-t; e=ops(ref,res["text"]); sizes=[round(n/SR,1) for n,_a,_b in res["windows"]]
            done[f+"|"+r]={"wrong":e[0],"missing":e[1],"extra":e[2],"of":e[3],"pieces":len(sizes),"shortest":min(sizes),"longest":max(sizes),"seconds":round(s,1),"text":res["text"],"windows":res["windows"]}
            json.dump(done,open(out,"w",encoding="utf-8"),ensure_ascii=False); print("%-12s %-9s %4d wrong %4d missing %3d extra of %5d = %5.2f %%  %3d pieces %4.1f-%4.1f s  %5.1f s"%(f,r,*e,100*sum(e[:3])/e[3],len(sizes),min(sizes),max(sizes),s))
