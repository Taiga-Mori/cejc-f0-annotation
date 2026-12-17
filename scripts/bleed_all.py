"""CEJC の話者ごとの IC レコーダに回り込み除去（とらのすけ afb6096 と同じ処理）をかける。
python bleed_all.py <会話ID...>     （会話 ID を省くと、まだ終わっていない会話をすべて）
  入力: その会話の話者マイクをすべてまとめて渡す（16kHz モノラルにそろえたもの。make16k.py を先に走らせる）
  出力: <作業場所>/audio/bleed/<会話>_IC0N.wav（16kHz モノラル PCM16）と <会話>_bleed_log.json

長い会話（最長 354 分）は、そのまま渡すとメモリが足りないので時間で区切って処理する。
区切りの前に WARM 秒の助走を付けて処理し、助走の分は捨てる（とらのすけのウォームスタートは
先頭 warm_sec=60 秒で学習するので、各区間の頭でフィルタが適応した状態になる）。
区間ごとに遅れを測り直すため、話者が動く会話では追従が少し良くなる。
マイクが 1 本だけの会話も、処理をそろえるため同じ経路を通す（高域通過だけがかかる）。
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
from make16k import path_16k  # noqa: E402  16kHz モノラルにそろえた音声の場所

sys.path.insert(0, os.environ.get("BLEED_LIB", "/n/work6/mori/tranosuke-eval/c5/bleed_prefix_snapshot"))
from maai_bleed import DEFAULTS, process_session  # noqa: E402

WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
SR = 16000
WARM = 60.0                                     # 助走（とらのすけの warm_sec と同じ）
BUDGET = float(os.environ.get("BLEED_BUDGET", 6000))  # 「本 × 秒」の目安。これを本数で割って区間の長さを決める
MIN_BLOCK, MAX_BLOCK = 300.0, 1800.0

files = json.loads((WORK / "data/files.json").read_text())
out_dir = WORK / "audio/bleed"
out_dir.mkdir(parents=True, exist_ok=True)


def done(conv):
    mics = files[conv]["speaker_mics"]
    return bool(mics) and (out_dir / f"{conv}_bleed_log.json").exists() and all((out_dir / f"{conv}_{m}.wav").exists() for m in mics)


def run(conv):
    mics = files[conv]["speaker_mics"]
    if not mics:
        return
    names, paths = list(mics), [str(path_16k(conv, m)) for m in mics]
    n = min(sf.info(p).frames for p in paths)   # 長さが少し違うときは短いほうに合わせる
    if len(names) == 1:
        # 相手のマイクがないので回り込み除去はできない（回り込みもない）。そのまま次の段へ送る
        x, sr = sf.read(paths[0], frames=n, dtype="float64", always_2d=True)
        y = np.clip(np.round(np.ascontiguousarray(x[:, 0]) * 32767), -32768, 32767).astype(np.int16)
        sf.write(str(out_dir / f"{conv}_{names[0]}.wav"), y, SR, subtype="PCM_16")
        (out_dir / f"{conv}_bleed_log.json").write_text(json.dumps(
            {"conversation": conv, "mics": names, "inputs": paths, "audio_sec": n / SR, "sec": 0.0,
             "skipped": "マイクが 1 本なので回り込み除去はかけず、そのまま写した", "blocks": []},
            indent=1, ensure_ascii=False))
        print(f"BLEED_COPY {conv} 1本 {n / SR / 60:.1f}分（回り込み除去なし）", flush=True)
        return
    block = float(np.clip(BUDGET / len(names), MIN_BLOCK, MAX_BLOCK))
    nblk = max(1, int(np.ceil(n / SR / block)))
    outs = [sf.SoundFile(out_dir / f"{conv}_{m}.wav", "w", SR, 1, "PCM_16") for m in names]
    logs, t0 = [], time.perf_counter()
    try:
        for b in range(nblk):
            s = int(b * block * SR)
            w = min(s, int(WARM * SR))          # 助走（先頭の区間には付かない）
            e = min(n, int((b + 1) * block * SR))
            xs = [np.ascontiguousarray(sf.read(p, start=s - w, frames=e - (s - w), dtype="float64", always_2d=True)[0][:, 0])
                  for p in paths]
            ys, log = process_session(xs, SR)
            for f, y in zip(outs, ys):
                y = np.pad(y, (0, max(0, (e - (s - w)) - len(y))))[:e - (s - w)][w:]
                f.write(np.clip(np.round(y * 32767), -32768, 32767).astype(np.int16))
            log.update(block=b, start_sec=s / SR, end_sec=e / SR, warm_sec=w / SR)
            logs.append(log)
            print(f"  {conv} 区間 {b + 1}/{nblk} {s / SR:.0f}-{e / SR:.0f}秒 "
                  f"遅れ修復 {log['delay_repairs']} 経過 {time.perf_counter() - t0:.0f}秒", flush=True)
    finally:
        for f in outs:
            f.close()
    dt = time.perf_counter() - t0
    (out_dir / f"{conv}_bleed_log.json").write_text(json.dumps(
        {"conversation": conv, "mics": names, "inputs": paths, "audio_sec": n / SR, "sec": dt,
         "block_sec": block, "n_blocks": nblk, "warm_sec": WARM, "blocks": logs},
        indent=1, ensure_ascii=False, default=float))
    print(f"BLEED_OK {conv} {len(names)}本 {n / SR / 60:.1f}分 {dt:.0f}秒 実時間比 {dt / (n / SR):.3f}", flush=True)


if __name__ == "__main__":
    convs = sys.argv[1:] or [c for c in files if files[c]["speaker_mics"] and not done(c)]
    for c in convs:
        if done(c):
            print("済", c, flush=True)
            continue
        run(c)
    print("BLEED_BATCH_DONE", len(convs), flush=True)
