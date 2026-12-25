cd /d/ry-dist/tb34/tables/work; . ./env.sh
$PY -B text.py $S/fresh200 fresh200.json | tail -1
$PY -B text.py $B/probes/images probes.json | tail -2
