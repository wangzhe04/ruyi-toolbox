import wave,sys,random,numpy as np
S=sys.argv[1]; lines=[l.strip() for l in open("zh.txt",encoding="utf-8") if l.strip()]; g=np.random.default_rng(3)
def load(p): w=wave.open(p); return np.frombuffer(w.readframes(w.getnframes()),"<i2").astype(np.float32)
def save(p,x,ref): w=wave.open(p,"wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(np.clip(x,-32768,32767).astype("<i2").tobytes()); w.close(); open(p+".txt","w",encoding="utf-8").write(ref); print(p,round(len(x)/16000,1),"s")
def trim(a,edge): nz=np.flatnonzero(np.abs(a)>200); return a[max(0,nz[0]-edge):nz[-1]+edge]
clips=[load("%s/tts/s%02d.wav"%(S,i)) for i in range(len(lines))]
save("dense.wav",np.concatenate([trim(a,160) for a in clips]),"\n".join(lines))          # one sentence runs into the next, no pause at all
def noise(x,db): v=np.sqrt(np.mean(x[np.abs(x)>200]**2)); return x+g.normal(0,v*10**(-db/20),len(x))
save("dense_noise.wav",noise(np.concatenate([trim(a,160) for a in clips]),5),"\n".join(lines))
save("noise5.wav",noise(load("para_zh.wav"),5),open("para_zh.wav.txt",encoding="utf-8").read())
