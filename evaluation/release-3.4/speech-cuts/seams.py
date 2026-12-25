"""What stands at the seams: a stop in the middle of a sentence, a character lost or doubled. python seams.py <out.json>"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json,sys,re,difflib
sys.stdout.reconfigure(encoding="utf-8")
R=EVAL+"rec/"; done=json.load(open(sys.argv[1],encoding="utf-8")); show=len(sys.argv)>2
keep=lambda s:re.sub(r"[^\u4e00-\u9fff0-9a-zA-Z]","",s).lower()
rows={}
for key,d in done.items():
    f,r=key.split("|"); ref=open(R+f+".wav.txt",encoding="utf-8").read(); body=d["text"].encode("utf-8"); K=keep(ref)
    inside=[]; n=0                                        # after how many bare characters of the reference a sentence or clause ends
    ends=set()
    for ch in ref:
        if keep(ch): n+=1
        else: ends.add(n)
    m=difflib.SequenceMatcher(None,K,keep(d["text"]),autojunk=False); back={}
    for a,b,size in m.get_matching_blocks():
        for i in range(size): back[b+i]=a+i
    bad=cut=0; words=[]
    for size,a,b in d["windows"][:-1]:
        left=body[:b].decode("utf-8"); right=body[b:].decode("utf-8"); at=len(keep(left)); before=back.get(at-1); after=back.get(at)
        lost=before is None or after is None or after!=before+1; mid=before is not None and (before+1) not in ends
        stop=bool(re.search(r"[。！？.!?，,、；;]\s*$",left)); cut+=mid; hurt=lost or mid and stop
        if hurt: bad+=1; words.append(left[-9:]+"|"+right.lstrip()[:9]+(" LOST" if lost else ""))
    rows[(f,r)]=(len(d["windows"])-1,cut,bad,words)
tot={}
for (f,r),(s,c,b,w) in rows.items():
    d=done[f+"|"+r]; t=tot.setdefault(r,[0,0,0,0,0,0.]); t[0]+=s; t[1]+=c; t[2]+=b; t[3]+=d["wrong"]+d["missing"]+d["extra"]; t[4]+=d["of"]; t[5]+=d["seconds"]
    print("%-12s %-9s %2d seams, %2d inside a sentence, %2d hurt  %s"%(f,r,s,c,b,"  ".join(w) if show else ""))
for r,t in tot.items(): print("SUM %-9s %3d seams, %3d inside a sentence, %3d hurt; %3d of %d units wrong = %.2f %%; %.0f s"%(r,*t[:4],t[4],100*t[3]/t[4],t[5]))
