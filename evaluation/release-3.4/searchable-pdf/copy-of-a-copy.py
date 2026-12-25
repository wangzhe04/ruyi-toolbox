# a copy made searchable and handed in again: must be called searchable. A page from another scanner program is imitated by our own layer moved a little.
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys,os,io; sys.path[:0]=[SRC+'/scan-text']; sys.stdout.reconfigure(encoding='utf-8')
M=MODELS+'PP-OCRv6_small_'; os.environ.update(RUYI_SCAN_TEXT_DETECT=M+'det_onnx',RUYI_SCAN_TEXT_READ=M+'rec_onnx')
from pathlib import Path; from PIL import Image
from ruyi_scan_text import see,searchable as s; from ruyi_scan_text.lines import arrange; from ruyi_scan_text.pages import open_pages
eyes=see.make()
for n in ('columns-02','skew-05','heic','600dpi-bw'):
    b=io.BytesIO(open(EVAL+'look/%s.pdf'%n,'rb').read()); k=open_pages(b); im=k.page(1); f=eyes.page(im); k.close(); r={'page':1,'size':list(im.size),'turned':f['turned'],'tilt':round(f['tilt'],1),'lines':arrange(f)}
    try: m=s.make(b,[r],Path(EVAL+'look/again.pdf')); print(n,'ADDED AGAIN',m)
    except s.CopyProblem as e: print(n,e)
