import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import io,shutil,subprocess,sys
from pathlib import Path
R=Path(EVAL+'look/copy'); shutil.rmtree(R,ignore_errors=True); shutil.copytree(SRC+'/scan-text',R,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache'))
S='ruyi_scan_text/searchable.py'
M=[(S,"    if straight > 0 and tall > .2 * high:","    if False:",'tilt correction off'),
(S,"if sum(there(*one) for one in lines) < .9 * len(lines):","if not any(there(*one) for one in lines):",'one good line is enough'),
(S," and near(at // 2 + len(codes) - 1, spot(tail))","",'end of the line not checked'),
(S,"if len(both) == 2 and all(72 < n <= 1200 for n in both):","if False:",'dpi never used'),
(S,"if len(both) == 2 and all(72 < n <= 1200 for n in both):","if len(both) == 2:",'any dpi believed'),
(S,"    if book.image.mode == \"1\":\n","    if False:\n",'black and white as grey'),
(S,"return 1000 if unicodedata.east_asian_width(ch) in \"WFA\" else 500","return 1000",'all letters wide'),
(S," or kind == 0xEE and data[at + 4:at + 9] == b\"Adobe\"","",'Adobe note dropped'),
(S,"0 Tc 0 Tw 100 Tz 0 Ts","",'spacing not reset'),
(S,"            along, long, high = (-level[1], level[0]), high, long\n","            pass\n",'columns lie flat'),
(S,"                if _own(page) != own:","                if False:",'same page twice'),
(S,"                raise CopyProblem(\"做出来的副本第 %d 页和原件看上去不一样，没有留下它。\" % number)","                pass",'look not checked'),
(S,"                lines = [t for t in lines if len(","                lines = [t for t in lines if True or len(",'header doubled'),
(S,"                if place.error:","                if False:",'full disk unnoticed'),
(S,"image = book.page(number, FULL, True)","image = book.page(number, None, True)",'large pictures shrunk'),
('ruyi_scan_text/pages.py',"                    low, high = 0, 65535","                    pass",'grey stretched')]
only=sys.argv[1:]
for f,a,b,name in M:
    if only and not any(o in name for o in only): continue
    p=R/f; s=io.open(p,encoding='utf-8',newline='').read(); lf=s.replace('\r\n','\n')
    if lf.count(a)!=1: print('?? ',lf.count(a),name,flush=True); continue
    io.open(p,'w',encoding='utf-8',newline='').write(lf.replace(a,b))
    r=subprocess.run([sys.executable,'-B','-W','ignore','-m','unittest','-f','tests.test_searchable'],cwd=R,capture_output=True,text=True,encoding='utf-8',errors='replace')
    print('caught  ' if r.returncode else 'SURVIVED',name,flush=True); io.open(p,'w',encoding='utf-8',newline='').write(s)
