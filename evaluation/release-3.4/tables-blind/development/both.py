"""the known sets from their caches with the present judge()"""
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"../.."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import pickle, sys
sys.path[:0] = [EVAL+'tables/work', SRC+'/evaluation/document-parser']
import score as S, tables as T
sys.stdout.reconfigure(encoding='utf-8')
B = EVAL+'tb33/blind-tables/'
for truth, pkl in ((B + 'truth.json', 'images.pkl'), (EVAL+'tables/blind/truth.json', 'blind.pkl')):
    if len(sys.argv) > 1 and sys.argv[1] not in pkl: continue
    R = {}
    for k, seen in pickle.load(open(pkl, 'rb')).items():
        for t in seen['tables']: T.judge(t)
        R[k] = T.output(seen)
    print('=====', pkl); S.run(truth, R, '-v' in sys.argv)
