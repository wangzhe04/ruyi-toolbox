export RUYI_SCAN_TEXT_DETECT=$RUYI_MODELS/PP-OCRv6_small_det_onnx RUYI_SCAN_TEXT_READ=$RUYI_MODELS/PP-OCRv6_small_rec_onnx PYTHONIOENCODING=utf-8 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
PY=/d/ry-dist/tb33/env-scan/Scripts/python.exe
B=$RUYI_EVAL/tb33/blind-tables; W=$RUYI_EVAL/tables/work; S=$RUYI_EVAL/tb33/scan; C=$RUYI_SRC/evaluation/document-parser
