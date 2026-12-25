"""Puts the finished set, the sums and the texts into the folder for the release. Refuses if anything is left to fill in."""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import hashlib,re,shutil,sys
from pathlib import Path
SET=Path(EVAL+"package/b3"); OUT=Path(EVAL+"out/toolbox-3.3"); N=Path(EVAL+"notes"); first=sys.argv[1]
sha=lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
z=SET/"RuyiToolbox-0.1.3-Windows-x64.zip"; h=sha(z); assert h==sha(Path(EVAL+"package/b4")/z.name),"the two builds differ"
def body(name):
    t=(N/name).read_text("utf-8").replace("@SHA@",h).replace("@SIZE@",str(round(z.stat().st_size/1048576))).replace("@FIRST@",first)
    t=re.sub(r"<!-- (?:用户同意试下 SenseVoice|change this once the user has agreed to the test download)[^>]*-->","",t)
    assert not re.search(r"@[A-Z]+@|<!--",t),re.findall(r"@[A-Z]+@|<!--.*",t); return t.strip()+"\n"
(OUT/"packages").mkdir(parents=True,exist_ok=True)
for name,to in (("release-notes-component-manager-0.1.3.md","release-body.md"),("release-notes-scan-text-0.1.0.md","scan-text-0.1.0-notes.md"),("toolbox-pr-cm013.md","pull-request.md")): (OUT/to).write_text(body(name),"utf-8",newline="\n")
shutil.copyfile(z,OUT/z.name); rows=["%s *%s"%(h,z.name)]
for f in sorted((SET/"packages").iterdir()): shutil.copyfile(f,OUT/"packages"/f.name); rows.append("%s *packages/%s"%(sha(f),f.name))
(OUT/"SHA256SUMS.txt").write_text(rows[0]+"\n","ascii",newline="\n"); (OUT/"SHA256-all.txt").write_text("\n".join(rows)+"\n","ascii",newline="\n")
for r in rows: s,_,n=r.partition(" *"); assert sha(OUT/n)==s,n
print("\n".join(rows)); print({p.name:p.stat().st_size for p in OUT.iterdir() if p.is_file()})
