# 置き場所と使う環境をここだけで決める。各スクリプトが冒頭で読み込む。
# どれも環境変数で上書きできる（例: PY_F0=~/venv/bin/python bash run_intensity.sh）。
# 別の計算機群・別のコーパスの置き場所に移すときは、このファイルだけ直せばよい。

# このリポジトリの場所（scripts/ の親）。どこに置いても自動で決まる
E=${E:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
# 音声と CSV の置き場所。大きいので別のディスクに逃がすこともできる
W=${F0_WORK:-$E}
L=$W/logs

# ---- 使う Python ----------------------------------------------------------
# F0・強度・回り込み除去（requirements/cpu.txt）。GPU は要らない
PY_F0=${PY_F0:-/n/work6/mori/tranosuke-eval/envs/pyworld/bin/python}
# MossFormerGAN（requirements/gan.txt）。GPU が要る
PY_GAN=${PY_GAN:-/n/work6/mori/tranosuke-eval/envs/clearvoice/bin/python}

# ---- 外から持ってくるもの -------------------------------------------------
# 回り込み除去のライブラリ（とらのすけ afb6096 の third_party/maai_bleed を写したもの）
export BLEED_LIB=${BLEED_LIB:-/n/work6/mori/tranosuke-eval/c5/bleed_prefix_snapshot}
# parselmouth（Praat）。pyworld 環境に pip がないので --target で別置きにしてある
export PMLIB=${PMLIB:-$E/envs/pmlib}
# MossFormerGAN の重みの置き場（checkpoints/ がこの下にできる。初回は自動で落ちてくる）
export CLEARVOICE_WORK=${CLEARVOICE_WORK:-/n/work6/mori/tranosuke-eval/envs/clearvoice_work}
# CEJC 本体（音声と転記）と、そのリレーショナルデータベース版
export CEJC_ROOT=${CEJC_ROOT:-/n/rd3/CEJC/data}
export CEJC_DB=${CEJC_DB:-/n/work6/mori/Data/CEJC/cejc-rdb/cejc.db}
export F0_WORK=$W

# ---- 計算機の割り当て -----------------------------------------------------
# CPU のワーカーを置く計算機（ssh で入れること）
HOSTS_CPU=${HOSTS_CPU:-"sacs16 sacs17 ampc12"}
# 回り込み除去を置く計算機（メモリを食うので 1 台に寄せている）
HOST_BLEED=${HOST_BLEED:-sacs11}
# GAN を回す「計算機:GPU 番号」の並び
GPUS_SPEC=${GPUS_SPEC:-"sacs06:4 sacs06:5 sacs06:6 sacs06:7 sacs11:5 sacs11:6 sacs11:7 sacs12:0 sacs12:1 sacs12:2 sacs12:3 sacs12:4"}

# 計算機ごとの加減（既定から変えたいものだけ書く）
declare -A CPU_MAX=( [ampc12]=16 )            # 同時に走らせる上限
declare -A CPU_ENV=( [ampc12]="MEM_RESERVE=3" )  # ワーカーに渡す環境変数
CPU_MAX_DEFAULT=${CPU_MAX_DEFAULT:-12}        # F0 の既定
INT_MAX_DEFAULT=${INT_MAX_DEFAULT:-16}        # 強度の既定（CPU をほとんど使わないので多めでよい）
BLEED_MAX=${BLEED_MAX:-10}                    # 回り込み除去（1 件 10GiB 使う）
