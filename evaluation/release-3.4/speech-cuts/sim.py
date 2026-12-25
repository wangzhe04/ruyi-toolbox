"""No model: how often does a cut fall between two sentences? Known, because the recordings are joined here."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import wave,glob,random,sys,numpy as np
S=EVAL+"scratch/tts/"; SR=16000; L=28*SR; HOP=160
def load(i): w=wave.open(S+"s%02d.wav"%i); a=np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)/32768; nz=np.flatnonzero(np.abs(a)>200/32768); return a[max(0,nz[0]-160):nz[-1]+160]
clips=[load(i) for i in range(40)]
def make(seed,snr,gaps):
    R=random.Random(seed); g=np.random.default_rng(seed); order=[R.randrange(40) for _ in range(60)]; parts=[]; ends=[]; n=0
    for i in order:
        parts.append(clips[i]); n+=len(clips[i]); gap=int(R.choice(gaps)*SR); ends.append((n,n+gap)); parts.append(np.zeros(gap,np.float32)); n+=gap
    x=np.concatenate(parts); v=np.sqrt(np.mean(x[np.abs(x)>200/32768]**2)); return (x+g.normal(0,v*10**(-snr/20),len(x)).astype(np.float32) if snr<90 else x),x
def rule(low,limit,edge=50):
    def f(x):
        out=[]; at=0
        while len(x)-at>L:
            a,b=at+int(low*SR),at+min(L,len(x)-at-5*SR); p=x[a:b]; e=np.convolve(np.add.reduceat(p*p,np.arange(0,len(p)-HOP+1,HOP)),np.ones(20),"valid")
            calm=np.flatnonzero(e<=limit(e)); run=np.split(calm,np.flatnonzero(np.diff(calm)>1)+1)[-1]; at=a+(int(run[-1])-min(len(run)//2,edge)+10)*HOP; out.append(at)
        return out
    return f
F=3200*1e-7
rules={"blind":lambda x:list(range(L,len(x),L)),"quietest":rule(10,lambda e:e.min()),"x2":rule(10,lambda e:max(2*e.min(),F))}
for k in (.01,.02,.03,.05,.1,.2): rules["+%g"%k]=rule(10,lambda e,k=k:max(e.min()+k*(np.median(e)-e.min()),F))
for lo in (14,18): rules["%d +0.03"%lo]=rule(lo,lambda e:max(e.min()+.03*(np.median(e)-e.min()),F))
for name,gaps in (("no pause",[0]),("short pauses 0.1-0.3",[.1,.2,.3]),("usual 0.25-1.5",[.25,.4,.6,.9,1.5])):
    print("\n"+name); print("%-10s"%"rule"+"".join("%16s"%("clean" if s>90 else "%d dB"%s) for s in (99,20,10,5,0,-3)))
    data={s:[make(seed,s,gaps) for seed in range(12)] for s in (99,20,10,5,0,-3)}
    for r,f in rules.items():
        row="%-10s"%r
        for s in data:
            hit=n=0; size=[]
            for x,clean in data[s]:
                c=f(x); n+=len(c); size.append(len(x)/SR/(len(c)+1)); hit+=sum(np.sqrt(np.mean(clean[q-800:q+800]**2))<.004 for q in c)
            row+="%8.0f%% %4.1fs "%(100*hit/n,np.mean(size))
        print(row)
