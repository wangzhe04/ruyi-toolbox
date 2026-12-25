import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,re,difflib,sys
sys.stdout.reconfigure(encoding="utf-8"); keep=lambda s:re.sub(r"[^\u4e00-\u9fff0-9a-zA-Z]","",s).lower()
for name,f,r in (("small before","small.json","blind28"),("small now","small3.json","new"),("large before","large.json","blind28"),("large now","large.json","new")):
    d=json.load(open(EVAL+""+f,encoding="utf-8")); seams=inside=comma=end=stop=0
    for g in ("dense","dense_noise","para_zh","noise5","fast_zh","para_en","meet12","meet25"):
        k=g+"|"+r
        if k not in d: continue
        ref=open(EVAL+"rec/"+g+".wav.txt",encoding="utf-8").read(); kind={}; n=0
        for ch in ref:
            if keep(ch): n+=1
            elif ch in "。！？.!?\n": kind[n]="end"
            elif ch in "，、,；;：:" and kind.get(n)!="end": kind[n]="comma"
        t=d[k]["text"]; b=t.encode(); m=difflib.SequenceMatcher(None,keep(ref),keep(t),autojunk=False); back={y+i:x+i for x,y,s in m.get_matching_blocks() for i in range(s)}
        for _,s,e in d[k]["windows"][:-1]:
            left=b[:e].decode(); at=len(keep(left)); p=back.get(at-1); p=p+1 if p is not None else back.get(at); seams+=1; w=kind.get(p,"inside"); inside+=w=="inside"; comma+=w=="comma"; end+=w=="end"; stop+=w!="end" and bool(re.search(r"[。！？.!?]\s*$",left))
    print("%-13s %2d cuts: %2d at the end of a sentence, %2d at a comma, %2d inside a clause; full stop where none belongs: %d"%(name,seams,end,comma,inside,stop))
