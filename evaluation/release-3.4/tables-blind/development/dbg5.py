import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import json, sys
sys.path.insert(0, SRC+'/evaluation/document-parser')
from PIL import Image
import tables as T
f, text = sys.argv[1:3]
for key in sys.argv[3:]:
    page = json.load(open(text, encoding='utf-8'))['pages'][key]
    seen = T.look(Image.open(f + '/' + key + '.png'), page); keep = list(seen['tables']); T.place(seen, page); print(key, [r['why'] for r in seen['refused']])
    for table in keep:
        for index in {c["line"] for g in table["inside"].values() for c in g}:
            chars = sorted((c["px"], k, c["c"]) for k, g in table["inside"].items() for c in g if c["line"] == index)
            q = seen["quads"][index]; tall = q[3][1] - q[0][1]
            for (x, k, c), (x1, k1, c1) in zip(chars, chars[1:]):
                if k != k1:
                    w = sum(2 if ord(n) > 0x2E7F else 1 for n in (c, c1))
                    print(''.join(page['lines'][index]['text']), c, c1, 'distance/(tall*w)', round((x1 - x) / tall / w, 2))
