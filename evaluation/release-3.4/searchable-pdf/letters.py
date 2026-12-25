import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,io,time; sys.path[:0]=[SRC+'/scan-text']; sys.stdout.reconfigure(encoding='utf-8')
import pypdfium2 as pdfium, pypdfium2.raw as raw
from pathlib import Path; from PIL import Image
from ruyi_scan_text import searchable as s
chars=[c for c in Path(SRC+'/scan-text/ruyi_scan_text/characters.txt').read_text(encoding='utf-8').split('\n') if c and s.clean(c) and c not in '甲乙']
print(len(chars), [c for c in chars if len(c)>1][:20])
src=io.BytesIO(); Image.new('RGB',(1654,2339),'white').save(src,'PNG')
out=Path(EVAL+'pdf/letters.pdf'); odd=[]
# every character alone in the middle of a line, forty lines a page
for a in range(0,len(chars),1200):
    part=chars[a:a+1200]; lines=[{'text':'甲'+c+'乙','box':[.05+.09*(i%10),.02+.0079*(i//10),.05+.09*(i%10)+.05,.02+.0079*(i//10)+.007]} for i,c in enumerate(part)]
    row={'page':1,'size':[1654,2339],'turned':0,'tilt':0,'lines':lines}
    s.make(src,[row],out); d=pdfium.PdfDocument(out); t=d[0].get_textpage(); got=[raw.FPDFText_GetUnicode(t,i) for i in range(t.count_chars())]; d.close()
    text=''.join(chr(g) if g<0xD800 or g>0xDFFF else chr(g) for g in got); text=text.encode('utf-16-le','surrogatepass').decode('utf-16-le','replace')
    rows=text.replace('\r','').split('甲')[1:]
    for c,r in zip(part,rows):
        r=''.join(r.split())
        if r!=c+'乙': odd.append((c,hex(ord(c[0])),r))
print(len(odd),[(o[0],o[1],ascii(o[2])) for o in odd])
