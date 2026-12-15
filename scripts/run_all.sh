#!/bin/bash
# CEJC 全体の F0 抽出の段取り。
#   cd /n/work6/mori/cejc-f0-annotation-annotation/scripts && nohup setsid bash run_all.sh >> /n/work6/mori/cejc-f0-annotation/logs/run_all.log 2>&1 &
# 端末やセッションが落ちても続く。何度流しても、済んだところは飛ばして続きから進む。
# 各計算機のワーカーは空き具合を見て投入数を増減する（混んできたら新しく投入しないだけで、走っているものは止めない）。
set -u
E=/n/work6/mori/cejc-f0-annotation-annotation
W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}
L=$W/logs
mkdir -p $L $W/locks $W/audio $W/f0
NCONV=$(wc -l < $W/data/convs.txt)
GPUS=(sacs06:4 sacs06:5 sacs06:6 sacs06:7 sacs11:5 sacs11:6 sacs11:7 sacs12:0 sacs12:1 sacs12:2 sacs12:3 sacs12:4)
NG=${#GPUS[@]}

log() { echo "[$(date +%F' '%T)] $*"; }
count() { ls $1 2>/dev/null | wc -l; }

start_remote() {  # $1=計算機 $2=名前 $3=コマンド
  if timeout 20 ssh -n $1 "pgrep -f 'locks/$2 ' > /dev/null" 2>/dev/null; then
    log "起動済み: $1 $2"; return
  fi
  timeout 30 ssh -n $1 "cd $E/scripts && nohup setsid bash -c '$3' >> $L/$2.$1.log 2>&1 < /dev/null &" \
    && log "起動: $1 $2" || log "起動できなかった: $1 $2"
}

start_gan() {  # $1=計算機:GPU番号 $2=分担の番号
  local h=${1%%:*} g=${1#*:}
  timeout 30 ssh -n $h "pgrep -f 'worker_gan.sh $g $2 $NG' > /dev/null || (cd $E/scripts && nohup setsid bash worker_gan.sh $g $2 $NG >> $L/gan.$h.$g.log 2>&1 < /dev/null &)" \
    && log "起動: $h GPU$g（分担 $2/$NG）" || log "起動できなかった: $h GPU$g"
}

log "=== 段取りの開始（会話 $NCONV 件）"

# 段 1: 回り込み除去（CPU）と、原音の F0（CPU）を同時に始める
start_remote sacs11 bleed "bash worker_bleed.sh 10"
start_remote sacs16 f0_orig "bash worker_f0.sh orig 12"
start_remote sacs17 f0_orig "bash worker_f0.sh orig 12"
start_remote ampc12 f0_orig "MEM_RESERVE=3 bash worker_f0.sh orig 16"

# 段 2: MossFormerGAN（GPU）。回り込み除去の出力を追いかける
for i in $(seq 0 $((NG - 1))); do start_gan ${GPUS[$i]} $i; done

# 回り込み除去の完了を見張ってフラグを立てる（GAN のワーカーが終われるように）
( until [ "$(count "$W/audio/bleed/*_bleed_log.json")" -ge $NCONV ]; do sleep 300; done
  touch $L/bleed.done; log "回り込み除去が終わった" ) &

# GAN の完了を見張ってフラグを立てる（F0 のワーカーが終われるように）
( until [ -f $L/bleed.done ] && [ "$(count "$W/audio/bleedgan/*.wav")" -ge "$(count "$W/audio/bleed/*.wav")" ]; do sleep 300; done
  touch $L/gan.done; log "GAN が終わった" ) &

# 段 3: 原音の F0 が終わったら、回り込み除去＋GAN の F0 に移る（CPU を食い合わせない）
until [ "$(count "$W/f0/orig/*.csv")" -ge $NCONV ]; do sleep 300; done
log "原音の F0 が終わった"
start_remote sacs16 f0_bleedgan "bash worker_f0.sh bleedgan 12"
start_remote sacs17 f0_bleedgan "bash worker_f0.sh bleedgan 12"
start_remote ampc12 f0_bleedgan "MEM_RESERVE=3 bash worker_f0.sh bleedgan 16"
until [ "$(count "$W/f0/bleedgan/*.csv")" -ge $NCONV ]; do sleep 300; done
log "回り込み除去＋GAN の F0 が終わった"

# 段 4: 集計
python3 $E/scripts/summarize.py >> $L/summarize.log 2>&1 && log "集計が終わった" || log "集計でつまずいた（logs/summarize.log）"
log "=== すべて終わった"
