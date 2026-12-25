import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import numpy as np
import tables as T
f, key = sys.argv[1:3]
page = json.load(open(sys.argv[3], encoding='utf-8'))['pages'][key]
m = T.meeting
def spy(lines, crossing, a, b, dark):
    r = m(lines, crossing, a, b, dark); print('meeting', round(a/T.MM,1), round(b/T.MM,1), r)
    for x in T.cluster([x for x, _, _ in crossing], 4): print(round(x/T.MM), dark[int(a)-4:int(b)+6, int(x)-1:int(x)+2].max(axis=1).astype(int).tolist())
    return r
T.meeting = spy
import time; t=time.time(); f=T.look(Image.open(f + '/' + key + '.png'), page); print([(t['rows'],t['cols']) for t in f[0]], time.time()-t)
