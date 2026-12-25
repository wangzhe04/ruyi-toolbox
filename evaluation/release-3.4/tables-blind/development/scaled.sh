cd /d/ry-dist/tb34/tables/work; . ./env.sh; export RUYI_SCAN_TEXT=$RUYI_SRC/scan-text
for d in scaled150 scaled300 odd; do $PY -B $C/tables.py read $d $d.json > $d.log 2>&1; done
