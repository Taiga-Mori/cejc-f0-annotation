"""10ms ごとの F0 を求めて CSV にする。python f0_extract.py <条件 orig|bleedgan> [会話ID...]
  条件 orig:     CEJC の元の音声（16kHz モノラルにそろえたもの）
  条件 bleedgan: 回り込み除去 → MossFormerGAN（上限 12dB）をかけた音声
  出力: <作業場所>/f0/<条件>/<会話>.csv（列 conversationID,f0ID,speakerID,time,f0Val）

F0 は pyworld の harvest（f0_floor=60, f0_ceil=700, frame_period=10ms）→ stonemask。無声は 0。
harvest は長さに比例してメモリを使う（300 秒で約 7GiB）ので、BLOCK 秒ずつに区切り、
前後に PAD 秒の余白を付けて処理して余白を捨てる（境界でのつながりを保つため）。
時刻は録音の先頭からの秒で、10ms の格子（0.000, 0.010, …）にそろえる。
f0ID は cejc.db の pointTone にならい「ミリ秒 8 桁 + マイク名」（例 00000130IC01）。
"""
import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np  # noqa: E402
import pyworld as pw  # noqa: E402
import soundfile as sf  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from make16k import path_16k  # noqa: E402  16kHz モノラルにそろえた音声の場所

WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
SR, HOP = 16000, 0.01
BLOCK, PAD = 60.0, 1.0
F0_FLOOR, F0_CEIL = 60.0, 700.0

cond = sys.argv[1]
files = json.loads((WORK / "data/files.json").read_text())
out_dir = WORK / "f0" / cond
out_dir.mkdir(parents=True, exist_ok=True)


def src_path(conv, mic):
    if cond == "orig":
        return path_16k(conv, mic)
    return WORK / "audio" / cond / f"{conv}_{mic}.wav"


def f0_of(path):
    """ファイル全体の F0（10ms ごと）。区切って処理し、10ms の格子にそろえてつなぐ。"""
    n = sf.info(path).frames
    nfr = int(n / SR / HOP)            # 格子の数（最後の端数は切り捨て）
    out = np.zeros(nfr, np.float32)
    step = int(BLOCK / HOP)
    for b0 in range(0, nfr, step):
        b1 = min(nfr, b0 + step)
        s = int(round((b0 * HOP - PAD) * SR))
        e = int(round((b1 * HOP + PAD) * SR))
        x, _ = sf.read(path, start=max(0, s), frames=min(e, n) - max(0, s), dtype="float64", always_2d=True)
        x = np.ascontiguousarray(x[:, 0])   # pyworld は連続した配列しか受け取らない
        if s < 0:
            x = np.pad(x, (-s, 0))     # 先頭は 0 で埋めて、余白の分だけ前にずらした形にそろえる
        if not np.any(x):
            continue
        f0, t = pw.harvest(x, SR, f0_floor=F0_FLOOR, f0_ceil=F0_CEIL, frame_period=HOP * 1000)
        f0 = pw.stonemask(x, f0, t, SR)
        k = int(round(PAD / HOP))      # 余白のフレーム数
        seg = f0[k:k + (b1 - b0)]
        out[b0:b0 + len(seg)] = seg.astype(np.float32)
    return out


def run(conv):
    mics = files[conv]["speaker_mics"]
    if not mics:
        return
    dst = out_dir / f"{conv}.csv"
    tmp = dst.with_suffix(".part")
    t0, rows = time.perf_counter(), 0
    with open(tmp, "w") as f:
        f.write("conversationID,f0ID,speakerID,time,f0Val\n")
        for mic in mics:
            v = f0_of(src_path(conv, mic))
            ms = (np.arange(len(v)) * round(HOP * 1000)).astype(np.int64)
            f.write("".join(f"{conv},{m:08d}{mic},{mic},{m / 1000:.3f},{x:.2f}\n" for m, x in zip(ms, v)))
            rows += len(v)
    tmp.rename(dst)
    print(f"F0_OK {cond} {conv} {len(mics)}本 {rows}行 {time.perf_counter() - t0:.0f}秒", flush=True)


if __name__ == "__main__":
    convs = sys.argv[2:] or [c for c in files if files[c]["speaker_mics"] and not (out_dir / f"{c}.csv").exists()]
    for c in convs:
        if (out_dir / f"{c}.csv").exists():
            print("済", c, flush=True)
            continue
        if cond != "orig" and not all((WORK / "audio" / cond / f"{c}_{m}.wav").exists() for m in files[c]["speaker_mics"]):
            print("音声がまだない", c, flush=True)
            continue
        run(c)
    print("F0_BATCH_DONE", cond, len(convs), flush=True)
