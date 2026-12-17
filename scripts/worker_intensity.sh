#!/bin/bash
# 強度（Praat Intensity）抽出のワーカー。$1 = 条件（orig|bleedgan）、$2 = 同時に走らせる上限。
# 計算は実時間の約 6000 倍速で、律速は音声の読み出し（I/O）。CPU はほとんど使わない。
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"
C=$1
# 二重起動よけ（同じ計算機で同じ役目のワーカーが動いていたら、何もせず終わる）
mkdir -p $L
PIDF=$L/pid.intensity_$C.$(hostname)
if [ -f $PIDF ] && kill -0 "$(cat $PIDF 2>/dev/null)" 2>/dev/null; then
  echo "すでに動いている（$(cat $PIDF)）"; exit 0
fi
echo $$ > $PIDF
# exec で起動すると trap が効かず PID ファイルが残るので、子として走らせて後始末する
cleanup() { rm -f "$PIDF"; [ -n "${DPID:-}" ] && kill "$DPID" 2>/dev/null; }
trap cleanup EXIT INT TERM

python3 $E/scripts/dispatch.py \
  --items $W/data/convs.txt \
  --done "$W/intensity/$C/{}.csv" \
  --claim $W/locks/intensity_$C \
  --cmd "nice -n 19 ionice -c3 env F0_WORK=$W OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES= $PY_F0 $E/scripts/intensity_extract.py $C {} >> $L/intensity_${C}_$(hostname).log 2>&1" \
  --max ${2:-16} --cores-per-job 1 --mem-per-job 0.3 --mem-reserve ${MEM_RESERVE:-8} --settle 5 &
DPID=$!
wait "$DPID"; rc=$?
exit $rc      # 後始末（cleanup）を通しても、dispatch の終了コードをそのまま返す
