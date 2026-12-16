# CEJC の F0 アノテーション

『日本語日常会話コーパス』（CEJC、200 時間・577 会話）の**話者ごとの IC レコーダの音声すべて**
（1786 本・626.1 時間）について、10ms ごとの F0（基本周波数）を求めて CSV にします。
音声は 2 とおり用意して、両方の F0 を出します。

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
data/files.json    会話ごとの音声ファイルの一覧
data/convs.txt     処理する会話の一覧（長い順）
audio/orig16k/     16kHz モノラルにそろえた音声（形式がそろっていないものだけ）
audio/bleed/       回り込み除去のあとの音声（中間、残す）
audio/bleedgan/    さらに GAN をかけた音声（F0 を取ったもと、残す）
f0/orig/<会話>.csv        原音の F0
f0/bleedgan/<会話>.csv    回り込み除去＋GAN の F0
results/           集計（summary.json、tables.md）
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

## 作り方

- **形式をそろえる**: CEJC の話者マイクは 16kHz モノラルが 1595 本、44.1kHz ステレオが 188 本、16kHz ステレオが 3 本です。
  そろっていないものは先に 16kHz モノラルに直します（`make16k.py`。チャンネルは 1 つ目、`resample_poly` で 16kHz に）。
  あとの処理はすべて 16kHz モノラルを入力にするので、2 つの条件で時刻も帯域もそろいます。
- **F0**: pyworld の `harvest`（`f0_floor=60`, `f0_ceil=700`, `frame_period=10ms`）→ `stonemask`。
  長い録音（最長 78.7 分）はメモリが足りないので 60 秒ずつに区切り、前後 1 秒の余白を付けて処理して余白を捨てます。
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

## 動かし方

```bash
cd /n/work6/mori/cejc-f0-annotation/scripts
/n/work6/mori/tranosuke-eval/envs/pyworld/bin/python make_list.py   # 音声の一覧を作る（最初の 1 回）
nohup setsid bash run_all.sh >> ../logs/run_all.log 2>&1 &
```

`run_all.sh` が計算機にワーカーを配り、回り込み除去・GAN・F0 を順に（一部は同時に）進めます。
端末やセッションが落ちても続きます。もう一度流せば、済んだところは飛ばして続きから進みます。

各ワーカーは `dispatch.py` を通して、**CPU の空きを見ながら 1 件ずつ投入**します。
混んできたら新しく投入しないだけで、走っているものは途中で止めません。
複数の計算機で同じ一覧を共有しても、ロック（`locks/`）で取り合いになりません。

使う環境（とらのすけの評価用のものをそのまま使っています）:

- 回り込み除去: `/home/mori/miniconda3/envs/tranosuke`、`maai_bleed` は `/n/work6/mori/tranosuke-eval/c5/bleed_prefix_snapshot`
- GAN: `/n/work6/mori/tranosuke-eval/envs/clearvoice`（重みは `envs/clearvoice_work/checkpoints`）
- F0: `/n/work6/mori/tranosuke-eval/envs/pyworld`

## 点検

```bash
F0_WORK=/n/work6/mori/cejc-f0-annotation \
  /n/work6/mori/tranosuke-eval/envs/pyworld/bin/python scripts/check_outputs.py 5 orig
```

抜き取りで、CSV の列・行数（音声の長さと合うか）・話者・時刻の刻み・F0 の範囲・有声の割合と、
音声の形式・長さ・原音との時刻のずれを調べます。条件に `bleed` や `bleedgan` を渡すと、
F0 がまだなくても音声だけを点検します。

## 結果

処理が終わったら `scripts/summarize.py` が `results/summary.json` と `results/tables.md` を作り、
ここに規模・2 条件の食い違い・韻律ラベルとの照合をまとめます。（処理中）
