import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,re,sys; sys.argv=["x"]; sys.path.insert(0,SRC+"/asr-shim"); exec(open(EVAL+"measure.py",encoding="utf-8").read().split('if __name__')[0].replace("from ruyi_asr_shim import qwen_backend as q","q=type('q',(),{'_split':None})").replace("from ruyi_asr_shim.audio import AudioBuffer",""))
fix=[("forty percent","40"),("40%","40"),("40 percent","40"),("six hundred","600"),("two thousand","2000"),("2,000","2000"),("fifty","50"),("two weeks","2 weeks"),("£","")]
def same(s):
    s=s.lower()
    for a,b in fix: s=s.replace(a,b)
    return s
units=lambda s: re.findall(r"[\u4e00-\u9fff]|[a-z']+|[0-9]+",re.sub(r"[^\u4e00-\u9fffa-z0-9' ]","",s.replace("-"," ")))
for name,files in (("small before",("small.json","blind28")),("small now",("small3.json","new")),("large before",("large.json","blind28")),("large now",("large.json","new"))):
    d=json.load(open(EVAL+""+files[0],encoding="utf-8")); t=[0,0,0,0]; rows=[]
    for f in ("dense","dense_noise","para_zh","noise5","fast_zh","para_en","meet12","meet25"):
        k=f+"|"+files[1]
        if k in d:
            ref=open(R+f+".wav.txt",encoding="utf-8").read(); hyp=d[k]["text"]; e=ops(same(ref),same(hyp)) if f=="para_en" else ops(ref,hyp); rows.append((f,sum(e[:3]))); t=[a+b for a,b in zip(t,e)]
    print(name,"wrong %d missing %d extra %d = %d of %d"%(*t[:3],sum(t[:3]),t[3]),rows)
