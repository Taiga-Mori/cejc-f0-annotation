#!/bin/bash
# F0 抽出のワーカー。$1 = 条件（orig|bleedgan）、$2 = 同時に走らせる上限（空き具合を見て自動で増減する）。
# bleedgan は音声ができるのを待ちながら進める。
E=/n/work6/mori/cejc-f0-annotation-annotation; W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}; L=$W/logs
C=$1
[ "$C" = bleedgan ] && WAIT="--wait-flag $L/gan.done" || WAIT=""
exec python3 $E/scripts/dispatch.py \
  --items $W/data/convs.txt \
  --done "$W/f0/$C/{}.csv" \
  --claim $W/locks/f0_$C \
  --cmd "nice -n 19 ionice -c3 env F0_WORK=$W OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES= /n/work6/mori/tranosuke-eval/envs/pyworld/bin/python $E/scripts/f0_extract.py $C {} >> $L/f0_${C}_$(hostname).log 2>&1" \
  --max ${2:-12} --cores-per-job 1 --mem-per-job 0.7 --mem-reserve ${MEM_RESERVE:-8} --settle 10 $WAIT
