# CEJC の F0 アノテーション

『日本語日常会話コーパス』（CEJC、200 時間・577 会話）の**話者ごとの IC レコーダの音声すべて**
（1786 本・626.1 時間）について、10ms ごとの F0（基本周波数）と**強度（Intensity、dB）**を求めて CSV にします。
音声は 2 とおり用意して、両方について出します。

| 条件 | 音声 |
|---|---|
| `orig` | CEJC の元の音声（16kHz モノラル、手を加えない） |
| `bleedgan` | 回り込み除去 → MossFormerGAN（上限 12dB の混ぜ戻し） |

`bleedgan` は、1 人 1 マイクの録音で**ほかの人の声がマイクに回り込む**分を消し、そのうえで雑音を抑えた音声です。
とらのすけでの評価（`/n/work6/mori/tranosuke-eval/EXPERIMENT_LOG.md` の 14 節）で、
MossFormerGAN 上限 12dB が F0 の有声/無声の判定をいちばん良くしたので、この組み合わせを選びました。

## 置き場所

このフォルダ（`/n/work6/mori/cejc-f0-annotation`）にすべて置きます。

```
scripts/           処理のスクリプト（git で管理）
scripts/config.sh  置き場所・使う Python・計算機の割り当て（別の環境へ移すならここだけ直す）
requirements/      pip で入れるものの一覧（cpu.txt と gan.txt）
data/files.json    会話ごとの音声ファイルの一覧
data/convs.txt     処理する会話の一覧（長い順）
audio/orig16k/     16kHz モノラルにそろえた音声（形式がそろっていないものだけ）
audio/bleed/       回り込み除去のあとの音声（中間、残す）
audio/bleedgan/    さらに GAN をかけた音声（F0 を取ったもと、残す）
f0/orig/<会話>.csv        原音の F0
f0/bleedgan/<会話>.csv    回り込み除去＋GAN の F0
intensity/orig/<会話>.csv      原音の強度
intensity/bleedgan/<会話>.csv  回り込み除去＋GAN の強度
envs/pmlib/        parselmouth（Praat）を置いた場所。pyworld 環境に pip がないため --no-deps で設置
results/           集計（summary.json、tables.md）と beep_convs.txt
logs/              処理の記録
```

音声と CSV は大きい（中間の音声 約 140GiB、16kHz にそろえた音声 約 8GiB、CSV 約 17GiB）ので
git には入れません（`.gitignore`）。
CEJC は契約上、データそのものを配れないため、このリポジトリにはスクリプトと結果の数字だけを置きます。

## CSV の形

列名は `cejc.db`（CEJC のリレーショナルデータベース版）の `pointTone` に合わせています。

```
conversationID,f0ID,speakerID,time,f0Val
C001_001,00000000IC01,IC01,0.000,0.00
C001_001,00000010IC01,IC01,0.010,0.00
C001_001,00000020IC01,IC01,0.020,112.34
```

| 列 | 中身 |
|---|---|
| `conversationID` | 会話 ID（`W007_004a` のように 1 セッションが分かれたものも含む） |
| `f0ID` | 「ミリ秒 8 桁＋マイク名」。`pointTone.toneID` と同じ作り方 |
| `speakerID` | `IC01` の形（`pointTone.speakerID`・`segTransUnit.speakerID` と同じ。転記テキストの `IC01_名前` ではない） |
| `time` | 録音の先頭からの秒。10ms の格子（0.000, 0.010, …）、小数 3 桁 |
| `f0Val` | F0（Hz、小数 2 桁）。**無声は 0** |

1 つの CSV に、その会話の話者マイクすべてが入ります（話者順 → 時刻順）。

強度の CSV も同じ形です。**行・時刻・話者の並びは F0 の CSV と 1 対 1 で一致します。**

```
conversationID,intensityID,speakerID,time,intensityVal
W004_005a,00000000IC01,IC01,0.000,-300.00
W004_005a,00001980IC01,IC01,1.980,28.17
```

| 列 | 中身 |
|---|---|
| `intensityID` | `f0ID` と同じ作り（ミリ秒 8 桁＋マイク名） |
| `intensityVal` | 強度（dB、小数 2 桁）。**値が出ないところと完全な無音は -300.00**（Praat の下限） |

## 作り方

- **形式をそろえる**: CEJC の話者マイクは 16kHz モノラルが 1595 本、44.1kHz ステレオが 188 本、16kHz ステレオが 3 本です。
  そろっていないものは先に 16kHz モノラルに直します（`make16k.py`。チャンネルは 1 つ目、`resample_poly` で 16kHz に）。
  あとの処理はすべて 16kHz モノラルを入力にするので、2 つの条件で時刻も帯域もそろいます。
- **F0**: pyworld の `harvest`（`f0_floor=60`, `f0_ceil=700`, `frame_period=10ms`）→ `stonemask`。
  長い録音（最長 78.7 分）はメモリが足りないので 60 秒ずつに区切り、前後 1 秒の余白を付けて処理して余白を捨てます。
- **強度**: Praat（parselmouth）の Intensity。`minimum_pitch=100Hz` を**全話者一律**に使います（`subtract_mean=True`）。
  `minimum_pitch` は窓の長さを決める唯一のつまみで、窓長 = `6.4 / minimum_pitch` = 64ms、
  Praat が「実効」と呼ぶ平滑化の幅はその半分の 32ms です。話者ごとに変えると窓長も話者ごとに変わり、
  低い男声はなめらかに・高い女声はギザギザになって、強度の時間変化を話者間で比べられなくなるため一律にしました
  （根拠は `EXPERIMENT_LOG.md` の「強度（Intensity）の追加」節）。
  Praat のフレームは中央寄せで 10ms の格子に載らないので、`time_step=2ms` で求めてから 10ms の格子へ補間します
  （補間の誤差は 0.01dB 未満）。300 秒ずつに区切り、前後 0.5 秒の余白を付けて処理します。
- **回り込み除去**: とらのすけ `afb6096` の `maai_bleed`（MaAI 由来、先頭 60 秒でフィルタを学習するウォームスタート）。
  長い会話は時間で区切り、区切りの前に 60 秒の助走を付けて処理します（助走の分は捨てる）。
  区切りごとに遅れを測り直すので、話者が動く会話では追従が少し良くなります。
- **MossFormerGAN**: ClearerVoice-Studio の `MossFormerGAN_SE_16K`。そのあと
  `y = 強調後 + 10^(−12/20) × 入力` で混ぜ戻し、雑音が最大 12dB までしか下がらないようにします。
- **マイクが 1 本だけの会話（19 会話）** は、参照にする相手のマイクがないので回り込み除去をかけられません。
  音声をそのまま次の段へ送るので、その 19 会話の `bleedgan` は「MossFormerGAN 上限 12dB だけ」になります
  （`audio/bleed/<会話>_bleed_log.json` に `skipped` と書いてあります）。
- 対象は話者ごとの IC レコーダ（`IC01`〜`IC15`、1786 本・626.1 時間。会話の長さの合計は 200.0 時間）。
  据え置きの IC レコーダ（`IC0A`・`IC0B`、700 本・246.2 時間）は複数の話者の声が混ざり、
  回り込み除去もできないので外しました。
  末尾が `ef` のファイル（5 本）は、同じ会話に通常版があるので使いません。

## 必要なもの

**データ**

| もの | 既定の場所 | 設定 |
|---|---|---|
| CEJC 本体（音声と転記） | `/n/rd3/CEJC/data` | `CEJC_ROOT` |
| CEJC のリレーショナルデータベース版 `cejc.db` | `/n/work6/mori/Data/CEJC/cejc-rdb/cejc.db` | `CEJC_DB` |

`cejc.db` は集計（`summarize.py`）でアクセント句と照らすときにだけ使います。F0 と強度を取るだけなら要りません。

**Python**。2 つ要ります（混ぜると `numpy` の系が衝突します）。

```bash
python3.10 -m venv env-cpu && env-cpu/bin/pip install -r requirements/cpu.txt   # F0・強度・回り込み除去
python3.10 -m venv env-gan && env-gan/bin/pip install -r requirements/gan.txt   # MossFormerGAN（GPU）
```

`praat-parselmouth` は `requirements/cpu.txt` に入っています。
いまの環境では、F0 用の環境に `pip` がなかったため `envs/pmlib/` に `--target` で別置きにしてあり、
`PMLIB` がそこを指しています。新しく venv を作るなら `PMLIB` は不要です（`sys.path` に入るので先頭の挿入は素通りします）。

MossFormerGAN の重み（131MiB）は初回に `huggingface` から自動で落ちてきて、`$CLEARVOICE_WORK/checkpoints/` に入ります。

**外から持ってくるコード**（1 つだけ）

回り込み除去の `maai_bleed`（912 行）は、とらのすけ `afb6096` の `third_party/maai_bleed` です。
元は MaAI（<https://github.com/MaAI-Kyoto/MaAI>、MIT License、Copyright (c) 2025 MaAI Development Team）の
`src/maai/bleed/` を commit `ec88ff4` の版から取り込み、オフライン処理用に手を入れたもの。
ライセンスの都合ではなく他プロジェクトの持ち物なので、このリポジトリには入れていません。
`BLEED_LIB` にその置き場所（`maai_bleed/` の親）を指してください。
`orig` 条件（CEJC の元の音声）だけなら要りません。

## 動かし方

設定は `scripts/config.sh` に集めてあります。別の計算機・別の置き場所で動かすときは、
このファイルを直すか、同じ名前の環境変数を渡してください。

```bash
# 置き場所（E はリポジトリの位置から自動で決まる）
F0_WORK=/n/work6/mori/cejc-f0-annotation   # 音声と CSV の出し先。大きいので別のディスクでもよい
PY_F0=.../env-cpu/bin/python               # F0・強度・回り込み除去を動かす Python
PY_GAN=.../env-gan/bin/python              # GAN を動かす Python
BLEED_LIB=...                              # maai_bleed/ の親
CEJC_ROOT=/n/rd3/CEJC/data
HOSTS_CPU="sacs16 sacs17 ampc12"           # CPU のワーカーを置く計算機（ssh で入れること）
HOST_BLEED=sacs11                          # 回り込み除去（1 件 10GiB 使うので 1 台に寄せる）
GPUS_SPEC="sacs06:4 sacs06:5 ..."          # GAN を回す「計算機:GPU 番号」
```

```bash
cd <このリポジトリ>/scripts
source config.sh && $PY_F0 make_list.py          # 音声の一覧を作る（最初の 1 回）
nohup setsid bash run_all.sh >> ../logs/run_all.log 2>&1 &
```

強度は音声がそろったあとで独立に流せます（GPU は不要、CPU もほとんど使わず、律速は音声の読み出し）。

```bash
cd <このリポジトリ>/scripts
nohup setsid bash run_intensity.sh >> ../logs/run_intensity.log 2>&1 &
```

`run_all.sh` が計算機にワーカーを配り、回り込み除去・GAN・F0 を順に（一部は同時に）進めます。
端末やセッションが落ちても続きます。もう一度流せば、済んだところは飛ばして続きから進みます。

各ワーカーは `dispatch.py` を通して、**CPU の空きを見ながら 1 件ずつ投入**します。
混んできたら新しく投入しないだけで、走っているものは途中で止めません。
複数の計算機で同じ一覧を共有しても、ロック（`locks/`）で取り合いになりません。

1 台だけで動かすこともできます（`HOSTS_CPU` を自分の計算機 1 台にし、`GPUS_SPEC` を持っている GPU だけにする）。
`orig` 条件の F0 と強度だけなら GPU も `maai_bleed` も要らず、`run_intensity.sh` の仕組みで全部まかなえます。

いまの実行で使っている環境（とらのすけの評価用のものをそのまま使っています）:

- F0・強度・回り込み除去: `/n/work6/mori/tranosuke-eval/envs/pyworld`（`+ envs/pmlib` の parselmouth）
- GAN: `/n/work6/mori/tranosuke-eval/envs/clearvoice`（重みは `envs/clearvoice_work/checkpoints`）
- `maai_bleed`: `/n/work6/mori/tranosuke-eval/c5/bleed_prefix_snapshot`

回り込み除去は以前 conda の `tranosuke` 環境（249 パッケージ）で動かしていましたが、
`maai_bleed` が要るのは `numpy`・`scipy`・`soundfile` だけなので、F0 と同じ環境に寄せました。

## 点検

```bash
F0_WORK=/n/work6/mori/cejc-f0-annotation \
  /n/work6/mori/tranosuke-eval/envs/pyworld/bin/python scripts/check_outputs.py 5 orig
```

抜き取りで、CSV の列・行数（音声の長さと合うか）・話者・時刻の刻み・F0 の範囲・有声の割合と、
音声の形式・長さ・原音との時刻のずれを調べます。条件に `bleed` や `bleedgan` を渡すと、
F0 がまだなくても音声だけを点検します。

**点検の結果（2026-12-16）**: 両方の条件からあわせて 12 会話を抜き取り、**すべて問題なし**。
行数は音声の長さとぴったり一致、時刻は 10ms 刻み、`f0ID` は時刻と話者から正しく組まれ、
話者は音声の構成と一致、原音と処理後の音声の**時刻のずれは 0 標本**でした。
F0 の中央値は話者ごとに 95〜225Hz で、男女の違いが素直に出ています。

## 結果（2026-12-16 完了）

会話 575、話者マイク 1786 本、音声 626.1 時間（会話の長さの合計 200.0 時間）。
F0 は 1 条件あたり **2 億 2539 万フレーム**（10ms ごと）、CSV は 8.7GiB＋8.6GiB（合わせて 17.3GiB）。

CSV は同じ文字の並びが多いので、配るときはよく縮みます（3 会話で実測した目安）。

| 圧縮 | もとの何% | 17.3GiB が | 速さ（42MiB の CSV 1 本あたり） |
|---|---|---|---|
| `gzip -6` | 14〜17% | 約 2.7GiB | 0.9 秒 |
| `zstd -3` | 8〜13% | 約 1.8GiB | **0.2 秒** |
| `zstd -19` | 約 9% | 約 1.6GiB | 30 秒 |
| `xz -6` | 4.5〜7% | **約 1.0GiB** | 15 秒 |

強度の CSV も同じように測りました（大・中・小の 3 会話 × 2 条件）。F0 より少し縮みにくいのは、
F0 は無声フレームの `0.00` が半分近く続くのに対し、強度は毎フレーム違う値が入るためです。

| 圧縮 | もとの何% | 18GiB が | 速さ（166MiB の CSV 1 本あたり） |
|---|---|---|---|
| `gzip -6` | 18.3〜19.4% | 約 3.4GiB | 2.8 秒 |
| `zstd -3` | 13.6〜15.3% | 約 2.6GiB | **0.2 秒** |
| `zstd -19` | 10.0〜11.5% | 約 1.9GiB | 43 秒 |
| `xz -6` | 7.0〜8.4% | **約 1.4GiB** | 61 秒 |

ふだん使いには `zstd -3`（速くて 1/10）、人に渡すときは `xz -6`（1/17）が向きます。
`f0/` と `intensity/` は圧縮せずに置いてあります（そのまま `cut` や `awk` で読めるようにするため）。

手元の Mac などに持っていくときは、固めながら流すのが速いです（圧縮より NFS からの読み出しが律速なので、
`zstd -3` で十分。`xz` に替えても 1GiB 減るかわりに 1 時間以上かかります）。

```bash
# 受け取る側で実行
ssh mori@sacs11 'cd /n/work6/mori/cejc-f0-annotation && tar -cf - f0 intensity | zstd -3 -T0' > cejc-f0-intensity.tar.zst
tar -xf cejc-f0-intensity.tar.zst       # zstd が入っていれば bsdtar が自動判別
```

| 条件 | フレーム数 | 有声の割合 | 探索範囲の外 | CSV の大きさ |
|---|---|---|---|---|
| 原音 | 225,386,877 | 51.94% | 0.251% | 8.7 GiB |
| 回り込み除去＋GAN 上限12dB | 225,386,872 | 38.72% | 0.435% | 8.6 GiB |

**2 つの条件の食い違い**（原音を基準にした変化量。どちらが正しいという話ではありません）

- 有声と無声が入れ替わったフレーム: **32.88%**（無声→有声 9.83%、有声→無声 23.05%）
- 両方が有声のフレーム: 28.89%。そのうち 20% を超えてずれるもの: 17.21%
- 細かいずれ（20% 以内のずれの二乗平均平方根）: 74.2 セント

有声が 51.94% → 38.72% と大きく減るのは、**原音のマイクに入っていたほかの人の声（回り込み）と雑音が消える**ためです。
1 人 1 マイクの録音では、自分が黙っている間もマイクに相手の声が入るので、原音の F0 は
「その話者の声」ではないフレームを多く含みます。回り込み除去はそれを消すので、無声になるフレームが増えます。

**韻律ラベルとの照合**（`cejc.db` の `segAP`、コア 20 会話・48,891 句）

| 条件 | アクセント句の末尾 0.2 秒で F0 が取れている割合 |
|---|---|
| 原音 | 95.34% |
| 回り込み除去＋GAN 上限12dB | **96.41%** |

話者が実際に話している区間（アクセント句）では、回り込み除去＋GAN のほうが F0 を取りこぼしません。
消えているのは「話していない区間に混じっていた他人の声」のほうだ、と読めます。
とらのすけでの評価（`/n/work6/mori/tranosuke-eval/EXPERIMENT_LOG.md` の 14 節）で
MossFormerGAN 上限 12dB が F0 の有声/無声の判定をいちばん良くしたことと揃う結果です。

**処理にかかった時間**: 回り込み除去 82.1 CPU時間（実時間比 0.41）、MossFormerGAN 約 79 GPU時間、
F0 抽出 約 285 CPU時間（2 条件）。6 台の計算機で空き具合を見ながら並列に流し、実時間で約 5 時間。

### 使うときの注意

- `f0Val` は探索範囲（60〜700Hz）のすぐ外に出ることがあります（原音で 0.251%、除去＋GAN で 0.435%）。
- マイクごとに録音の長さが数ミリ秒違う会話（`K001_019`・`T009_011a`・`T020_022c` の 3 件）では、
  回り込み除去がいちばん短いマイクに合わせるため、`bleedgan` の行が **1〜3 フレーム（10〜30ms）短い**です。
  時刻で突き合わせれば問題ありませんが、行の数をそろえて読む場合はご注意ください。
- マイクが 1 本の 19 会話は、`bleedgan` が「GAN 上限 12dB だけ」です（上の「作り方」を参照）。
- **F0 は音の大きさを見ません。** harvest は周期性だけで判断するので、ほとんど無音の区間でも値が付くことがあります。
  例えば `K009_009a` の IC02 は、原音のフレームの 72.2% が −80dB 未満（ほぼ無音）ですが、
  そこでも 7.08%（原音）・6.47%（除去＋GAN）のフレームに F0 が付いています。
  話している区間だけを使いたいときは、**同じ格子の強度の CSV**（`intensity/`）や転記テキストの発話区間
  （`cejc.db` の `segTransUnit`）と組み合わせて絞り込んでください。
- **強度は F0 より時間方向になまっています。** 窓が 64ms あるので、10ms 刻みで並んでいても隣り合うフレームは
  約 84% のデータを共有し、独立な分解能は 32ms 程度です。立ち上がりの鋭さなど速い変化を見る用途には向きません。
- **`intensityVal` の -300.00 は 2 つの意味を兼ねます**: 録音の先頭と末尾で窓が収まらず値が出ないところ
  （1 本につき前後 3 フレームほど）と、完全な無音のところです。足切りの閾値に使うときはご注意ください。
- **匿名化のビープが 89 会話に入っています**（次の節）。
- 集計のもとになる会話ごとの数字は `results/per_conv.json` にあります。

## ELAN で目で見る

`scripts/make_elan.py` が、CEJC の転記（`-transUnit.eaf`）を下敷きに、F0 と強度を ELAN で
並べて見られる一式を `elan/<会話>/` に書き出します。**両方の条件**（`orig` と `bleedgan`）の
音声と F0・強度が 1 つのフォルダに入るので、同じ画面で聞き比べ・見比べができます。

```bash
cd <このリポジトリ>/scripts && source config.sh
$PY_F0 make_elan.py C002_003
```

ELAN の時系列ビューア（マニュアル「The Timeseries Viewer」）に合わせて、**2 とおりの道**を両方そろえます。

| | 作るもの | 読ませ方 |
|---|---|---|
| **A. Praat 形式** | `<会話>_<マイク>_<条件>_f0.PitchTier`、`_int.IntensityTier`（マイク × 条件で 1 本ずつ） | 公式に対応している形式。Edit > Linked Files > Linked Secondary Files で足すだけで、列の指定も要らない |
| **B. CSV** | `<会話>_ts.csv` ＋ `_tsconf.xml` ＋ `.pfsx` | 全部を 1 枚にまとめ、表示の設定まで書いておく道。うまくいけば `.eaf` を開いた時点で並んで出る |

B の `.tsconf` は**公式には文書化されていません**（ELAN 7.0 のソースを読んだ人の報告にならっています）。
効かなければ A を使ってください。A は Praat で読み返して形式を確かめてあります。

段（パネル）は「マイクごとに F0 の段と強度の段」に組み、**同じ段に `orig` と `bleedgan` を重ねます**。
話者 2 人なら 4 段です。

書き出すときの約束ごと:

- **F0 の無声（`0.00`）は点を打ちません。** 打つと 0Hz として底を這う線になり、かえって読みにくいためです。
- **強度の `-300.00`（無音と、窓が収まらないところ）も点を打ちません。** 同じ理由です。
- 縦軸は F0 が 0〜400Hz、強度が 30〜90dB に固定してあります（`make_elan.py` の `RANGE`）。
- 動画（`MIX.mp4` など）は参照ごと外し、話者マイクの wav を条件ごとに写します（`<会話>_<マイク>_<条件>.wav`）。
- 2 条件で録音の長さが違う会話では、**短いほうのフレーム数に合わせます**。
- `.csv` のほうは無声の `0.00` も `-300.00` もそのまま入っています（縦軸の外に出るだけです）。

**別の計算機で開くとき**。`.eaf` と `_tsconf.xml` にはファイルの場所が絶対パスで入ります。
作るときに `--prefix` でその場所を渡すか、持っていった先で書き換えてください。

```bash
# 作るときに決める
$PY_F0 make_elan.py C002_003 --prefix /Users/<自分>/elan/C002_003

# あとから書き換える（展開したフォルダの中で。Mac の sed は -i のあとに '' が要る）
sed -i '' "s|file:///n/work6/mori/cejc-f0-annotation/elan/C002_003|file://$PWD|g" *.eaf *_tsconf.xml
```

## 匿名化のビープ

CEJC の公開版では、個人が特定できる言い方の音声が **1000Hz の純音**に差し替えてあります。
転記では、タグの中身がモーラ数ぶんの全角 `＊` になっているものがそれです。

```
(R ＊＊＊＊＊＊)   仮名化        339 箇所
(S ＊)            歌（著作権）   50 箇所
(M ＊) (D ＊)     言い直しなど   22 箇所
```

全部で **89 会話・366 箇所・1844 モーラ**（575 会話の 15%）。一覧は `results/beep_convs.txt` にあります
（会話 ID が 1 行ずつ。作り直すスクリプトは `scripts/find_beeps.py`）。

ビープのところは **F0 が 0**（1000Hz は探索の上限 700Hz を超えるので無声と見なされる）、
**強度は一定値のまま 1 フレームも動きません**（`C001_007` の IC05・1432.047〜1435.753 秒で 52.65dB のまま）。

いずれビープのない音声が手に入って作り直すときは、**この 89 会話を丸ごとやり直します**。
区間だけの差し替えはできません。回り込み除去は会話を通して適応するフィルタで、
ビープはその話者のマイクだけでなく同じ会話のほかのマイクにも回り込んで入っているためです。

```bash
cd <このリポジトリ>/scripts && source config.sh
while read -r c; do rm -f "${W:?}"/audio/bleed/"${c:?}"_* "${W:?}"/audio/bleedgan/"${c:?}"_* \
  "${W:?}"/{f0,intensity}/{orig,bleedgan}/"${c:?}".csv; done < "$E/results/beep_convs.txt"
nohup setsid bash run_all.sh >> ../logs/run_all.log 2>&1 &   # 消した会話だけ作り直される
```
