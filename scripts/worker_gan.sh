#!/bin/bash
# MossFormerGAN（＋上限 12dB）のワーカー。$1 = GPU 番号、$2/$3 = 分担。
# 回り込み除去の出力を追いかけ、回り込み除去が終わって自分の担当が残っていなければ終わる。
# ほかの人がその GPU を使っていたら、空くまで待ってから始める（メモリ 8GiB 以上空いたら動く）。
E=/n/work6/mori/cejc-f0-annotation; W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}; L=$W/logs
# 二重起動よけ（同じ計算機で同じ役目のワーカーが動いていたら、何もせず終わる）
mkdir -p $L
PIDF=$L/pid.gan.gpu$1.$(hostname)
if [ -f $PIDF ] && kill -0 "$(cat $PIDF 2>/dev/null)" 2>/dev/null; then
  echo "すでに動いている（$(cat $PIDF)）"; exit 0
fi
echo $$ > $PIDF
trap 'rm -f $PIDF' EXIT

export F0_WORK=$W CUDA_VISIBLE_DEVICES=$1 SHARD=$2/$3
while :; do
  free=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits -i $1 2>/dev/null | head -1)
  if [ "${free:-0}" -lt 8000 ]; then sleep 300; continue; fi
  /n/work6/mori/tranosuke-eval/envs/clearvoice/bin/python $E/scripts/gan_all.py
  rest=$(python3 -c "
import os,glob
W='$W'; i,n=$2,$3
src=sorted(glob.glob(W+'/audio/bleed/*.wav'))[i::n]
print(sum(not os.path.exists(W+'/audio/bleedgan/'+os.path.basename(p)) for p in src))")
  [ -f $L/bleed.done ] && [ "$rest" = 0 ] && break
  sleep 120
done
echo "GAN_WORKER_DONE $(hostname) GPU$1 $2/$3"
