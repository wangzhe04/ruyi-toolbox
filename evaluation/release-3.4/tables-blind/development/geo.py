"""what the present code finds on each page, lines only"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys, time
sys.path.insert(0, SRC+'/evaluation/document-parser')
from pathlib import Path
from PIL import Image
import table_lines as T
for p in sorted(Path(sys.argv[1]).glob(sys.argv[2] + '*.png')):
    t = time.time(); im, a, found, ref = T.find_tables(Image.open(p), 200); mm = 200/25.4
    print(p.stem, 'tilt %.1f' % a, 'read', [(f['rows'], f['cols'], f['doubt'][:4]) for f in found], 'refused', [(r['why'], [round(v/mm) for v in r['box']]) for r in ref if r['box'][2]-r['box'][0] > 20*mm], '%.1fs' % (time.time()-t), flush=True)
