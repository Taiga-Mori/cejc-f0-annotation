#!/bin/bash
# 強度抽出の段取り（orig と bleedgan の両方）。音声はどちらも揃っているので、待ち合わせは要らない。
#   cd /n/work6/mori/cejc-f0-annotation/scripts && nohup setsid bash run_intensity.sh >> /n/work6/mori/cejc-f0-annotation/logs/run_intensity.log 2>&1 &
# 端末やセッションが落ちても続く。何度流しても、済んだところは飛ばして続きから進む。
set -u
E=/n/work6/mori/cejc-f0-annotation
W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}
L=$W/logs
mkdir -p $L $W/locks $W/intensity/orig $W/intensity/bleedgan
NCONV=$(wc -l < $W/data/convs.txt)

log() { echo "[$(date +%F' '%T)] $*"; }
count() { ls $1 2>/dev/null | wc -l; }

start_remote() {  # $1=計算機 $2=名前 $3=コマンド
  timeout 30 ssh -n $1 "cd $E/scripts && nohup setsid bash -c '$3' >> $L/$2.$1.log 2>&1 < /dev/null &" \
    && log "起動: $1 $2" || log "起動を頼んだ（応答待ちで切れた）: $1 $2"
}

log "=== 強度抽出の開始（会話 $NCONV 件 × 2 条件）"

# 両条件を同時に流す。CPU はほとんど使わないので、計算を食い合う心配はない。
for h in sacs16 sacs17 ampc12; do
  start_remote $h intensity_orig     "bash worker_intensity.sh orig 16"
  start_remote $h intensity_bleedgan "bash worker_intensity.sh bleedgan 16"
done

until [ "$(count "$W/intensity/orig/*.csv")" -ge $NCONV ] && [ "$(count "$W/intensity/bleedgan/*.csv")" -ge $NCONV ]; do
  sleep 300
  log "進み具合: orig $(count "$W/intensity/orig/*.csv")/$NCONV, bleedgan $(count "$W/intensity/bleedgan/*.csv")/$NCONV"
done
log "=== 両条件とも終わった"
