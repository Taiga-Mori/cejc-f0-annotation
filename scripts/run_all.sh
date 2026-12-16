#!/bin/bash
# CEJC 全体の F0 抽出の段取り。
#   cd /n/work6/mori/cejc-f0-annotation/scripts && nohup setsid bash run_all.sh >> /n/work6/mori/cejc-f0-annotation/logs/run_all.log 2>&1 &
# 端末やセッションが落ちても続く。何度流しても、済んだところは飛ばして続きから進む。
# 各計算機のワーカーは空き具合を見て投入数を増減する（混んできたら新しく投入しないだけで、走っているものは止めない）。
set -u
E=/n/work6/mori/cejc-f0-annotation
W=${F0_WORK:-/n/work6/mori/cejc-f0-annotation}
L=$W/logs
mkdir -p $L $W/locks $W/audio $W/f0
NCONV=$(wc -l < $W/data/convs.txt)
GPUS=(sacs06:4 sacs06:5 sacs06:6 sacs06:7 sacs11:5 sacs11:6 sacs11:7 sacs12:0 sacs12:1 sacs12:2 sacs12:3 sacs12:4)
NG=${#GPUS[@]}

log() { echo "[$(date +%F' '%T)] $*"; }
count() { ls $1 2>/dev/null | wc -l; }

start_remote() {  # $1=計算機 $2=名前 $3=コマンド（同じ役目が動いていればワーカー側で終わる）
  timeout 30 ssh -n $1 "cd $E/scripts && nohup setsid bash -c '$3' >> $L/$2.$1.log 2>&1 < /dev/null &" \
    && log "起動: $1 $2" || log "起動を頼んだ（応答待ちで切れた）: $1 $2"
}

start_gan() {  # $1=計算機:GPU番号 $2=分担の番号
  local h=${1%%:*} g=${1#*:}
  timeout 30 ssh -n $h "cd $E/scripts && nohup setsid bash worker_gan.sh $g $2 $NG >> $L/gan.$h.$g.log 2>&1 < /dev/null &" \
    && log "起動: $h GPU$g（分担 $2/$NG）" || log "起動を頼んだ（応答待ちで切れた）: $h GPU$g"
}

log "=== 段取りの開始（会話 $NCONV 件）"

# 段 0: 標本化周波数・チャンネル数がそろっていない音声を 16kHz モノラルに直す（44.1kHz ステレオが 188 本ある）
log "16kHz モノラルにそろえる"
cat $W/data/convs.txt | xargs -P 8 -I{} nice -n 19 ionice -c3 \
  /n/work6/mori/tranosuke-eval/envs/pyworld/bin/python $E/scripts/make16k.py {} >> $L/make16k.log 2>&1
log "そろえた（$(ls $W/audio/orig16k/*.wav 2>/dev/null | wc -l) 本を変換）"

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
