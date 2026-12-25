# waits for a calmer computer, then builds the trial 0.1.4 twice (from the folder and from an export) and compares
calm=0
while [ $calm -lt 3 ]; do L=$(powershell -NoProfile -Command "\$s=0; 1..5 | ForEach-Object { \$s+=(Get-CimInstance Win32_Processor).LoadPercentage; Start-Sleep 3 }; [int](\$s/5)" | tr -d '\r'); if [ "${L:-100}" -lt 70 ]; then calm=$((calm+1)); else calm=0; sleep 60; fi; done
echo "load $L at $(date +%H:%M)"; O=$RUYI_EVAL/out/toolbox-0.1.4-trial; mkdir -p $O $RUYI_EVAL/b2
bash $RUYI_EVAL/package/pack.sh $RUYI_SRC $O; mkdir -p $RUYI_EVAL/export && git -C $RUYI_SRC archive HEAD | tar -x -C $RUYI_EVAL/export
bash $RUYI_EVAL/package/pack.sh $RUYI_EVAL/export $RUYI_EVAL/b2
(cd $O && sha256sum *.zip packages/*) > $RUYI_EVAL/one.txt; (cd $RUYI_EVAL/b2 && sha256sum *.zip packages/*) > $RUYI_EVAL/two.txt; cmp $RUYI_EVAL/one.txt $RUYI_EVAL/two.txt && echo same; cat $RUYI_EVAL/one.txt; echo "done $(date +%H:%M)"
