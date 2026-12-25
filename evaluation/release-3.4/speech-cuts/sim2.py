import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import wave,random,sys,numpy as np
S=EVAL+"scratch/tts/"; SR=16000; L=28*SR
def load(i): w=wave.open(S+"s%02d.wav"%i); a=np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)/32768; nz=np.flatnonzero(np.abs(a)>200/32768); return a[max(0,nz[0]-160):nz[-1]+160]
clips=[load(i) for i in range(40)]
def make(seed,snr=99,gaps=(.25,.4,.6,.9,1.5),scale=1,far=0):
    R=random.Random(seed); g=np.random.default_rng(seed); parts=[]; ends=[]; n=0
    for k in range(60):
        c=clips[R.randrange(40)]*(10**(-far/20) if far and k%2 else 1); parts.append(c); n+=len(c); gap=int(R.choice(gaps)*SR); ends.append((n,n+gap)); parts.append(np.zeros(gap,np.float32)); n+=gap
    x=np.concatenate(parts); loud=[c for c in clips]; v=np.sqrt(np.mean(np.concatenate(loud)**2)); quiet=np.zeros(len(x),bool); act=np.abs(x)>200/32768*(10**(-far/20) if far else 1)*.3
    return ((x+g.normal(0,v*10**(-snr/20),len(x)).astype(np.float32) if snr<90 else x)*scale).astype(np.float32),act,ends
def rule(limit,pick):
    def f(x):
        out=[]; at=0
        while len(x)-at>L:
            a,b=at+10*SR,at+min(L,len(x)-at-5*SR); p=x[a:b]; e=np.convolve(np.add.reduceat(p*p,np.arange(0,len(p)-159,160)),np.ones(20),"valid")
            calm=np.flatnonzero(e<=limit(e)); runs=np.split(calm,np.flatnonzero(np.diff(calm)>1)+1); run=runs[-1] if pick=="last" else max(runs,key=lambda r:(min(len(r),pick),r[0])); at=a+(int(run[-1])-min(len(run)//2,50)+10)*160; out.append(at)
        return out
    return f
F=3200*1e-7; m=lambda e:np.median(e)-e.min()
rules={"blind":lambda x:list(range(L,len(x),L)),"quietest":rule(lambda e:e.min(),"last"),"committed":rule(lambda e:max(e.min()+.02*m(e),F),"last")}
for s in (.02,.01,.005,.002):
    for pick in ("last",40): rules["%g%s"%(s,"" if pick=="last" else " long")]=rule(lambda e,s=s:max(e.min()*1.08,e.min()+s*m(e)),pick)
cases={"usual":{}, "20 dB":dict(snr=20),"10 dB":dict(snr=10),"5 dB":dict(snr=5),"0 dB":dict(snr=0),"short gaps":dict(gaps=(.1,.2,.3)),"short, 10 dB":dict(gaps=(.1,.2,.3),snr=10),"scaled .01":dict(scale=.01),"far -14":dict(far=14),"far -20":dict(far=20),"far -26":dict(far=26)}
print("%-10s"%""+"".join("%14s"%c for c in cases)); data={c:[make(s,**k) for s in range(10)] for c,k in cases.items()}
for r,f in rules.items():
    row="%-10s"%r
    for c in cases:
        n=border=word=0; size=[]
        for x,act,ends in data[c]:
            q=f(x); n+=len(q); size.append(len(x)/SR/(len(q)+1)); border+=sum(any(a-480<=k<=b+480 for a,b in ends) for k in q); word+=sum(act[k-800:k+800].mean()>.02 for k in q)
        row+=" %3.0f/%3.0f/%4.1f"%(100*border/n,100*word/n,np.mean(size))
    print(row)
print("each cell: % between sentences / % in a word / mean seconds of a piece")
