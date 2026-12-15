#!/bin/bash
# 回り込み除去のワーカー。$1 = この計算機で同時に走らせる上限（空き具合を見て自動で増減する）。
E=/n/work6/mori/cejc-f0-annotation; W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}; L=$W/logs
# 二重起動よけ（同じ計算機で同じ役目のワーカーが動いていたら、何もせず終わる）
mkdir -p $L
PIDF=$L/pid.bleed.$(hostname)
if [ -f $PIDF ] && kill -0 "$(cat $PIDF 2>/dev/null)" 2>/dev/null; then
  echo "すでに動いている（$(cat $PIDF)）"; exit 0
fi
echo $$ > $PIDF
trap 'rm -f $PIDF' EXIT

exec python3 $E/scripts/dispatch.py \
  --items $W/data/convs.txt \
  --done "$W/audio/bleed/{}_bleed_log.json" \
  --claim $W/locks/bleed \
  --cmd "nice -n 19 ionice -c3 env F0_WORK=$W OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 CUDA_VISIBLE_DEVICES= /home/mori/miniconda3/envs/tranosuke/bin/python $E/scripts/bleed_all.py {} >> $L/bleed_$(hostname).log 2>&1" \
  --max ${1:-10} --cores-per-job 2 --mem-per-job 10 --mem-reserve 48 --settle 30
