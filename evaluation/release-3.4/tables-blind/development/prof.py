import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import cProfile, pstats, json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import tables as T
page = json.load(open('images.json', encoding='utf-8'))['pages'][sys.argv[1]]
im = Image.open(EVAL+'tb33/blind-tables/images/%s.png' % sys.argv[1]); im.load()
p = cProfile.Profile(); p.enable(); seen = T.look(im, page); p.disable()
print([(t['rows'], t['cols']) for t in seen['tables']])
pstats.Stats(p).sort_stats('tottime').print_stats(14)
