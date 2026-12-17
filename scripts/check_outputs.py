"""できあがったものを抜き取りで点検する。python check_outputs.py [会話数（既定 5）] [条件 orig|bleedgan]

点検すること
- CSV: 列の並び、行数（音声の長さと合うか）、話者がそろっているか、時刻が 10ms ごとに並んでいるか、
  F0 の値の範囲、有声の割合、F0 の中央値
  （harvest の探索範囲は 60〜700Hz だが、そのあとの stonemask が値を細かく直すので、
  すぐ外側（50Hz 前後・705Hz など）に 0.5% ほど出る。pyworld の普通の挙動なので、
  範囲の外に出た割合が 2% を超えたときだけ知らせる）
- 音声: 16kHz モノラルか、長さが元の音声と合っているか（時刻がずれていないか）
- 原音と処理後の音声のずれ（相互相関のいちばん高い位置が 0 かどうか）
"""
import json
import os
import random
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
from make16k import path_16k

R = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
SR, HOP = 16000, 0.01
n_sample = int(sys.argv[1]) if len(sys.argv) > 1 else 5
cond = sys.argv[2] if len(sys.argv) > 2 else "orig"
files = json.loads((R / "data/files.json").read_text())

if cond == "orig" or (R / "f0" / cond).exists() and any((R / "f0" / cond).glob("*.csv")):
    done = sorted(p.stem for p in (R / "f0" / cond).glob("*.csv"))
else:   # F0 がまだなら、音声だけを点検する
    done = sorted({p.name.rsplit("_IC", 1)[0] for p in (R / "audio" / cond).glob("*_IC*.wav")})
picks = random.Random().sample(done, min(n_sample, len(done)))
print(f"条件 {cond}、できあがった {len(done)} 会話から {len(picks)} 会話を抜き取り: {picks}\n")

ng = 0
for conv in picks:
    mics = files[conv]["speaker_mics"]
    print(f"■ {conv}（話者マイク {len(mics)} 本）")

    # 期待するフレーム数（音声の長さから）
    want = {}
    for mic in mics:
        p = path_16k(conv, mic) if cond == "orig" else R / "audio" / cond / f"{conv}_{mic}.wav"
        i = sf.info(p)
        want[mic] = int(i.frames / i.samplerate / HOP)
        if (i.samplerate, i.channels) != (SR, 1):
            print(f"  × {mic} の音声が 16kHz モノラルでない: {i.samplerate}Hz {i.channels}ch"); ng += 1

    has_csv = (R / "f0" / cond / f"{conv}.csv").exists()

    # 音の大きさの移り変わり（原音 → 回り込み除去 → GAN）
    for mic in sorted(mics)[:2]:
        vals = []
        for nm, q in (("原音", path_16k(conv, mic)), ("除去", R / "audio/bleed" / f"{conv}_{mic}.wav"),
                      ("＋GAN", R / "audio/bleedgan" / f"{conv}_{mic}.wav")):
            if not Path(q).exists():
                continue
            z, _ = sf.read(q, frames=SR * 120, dtype="float32", always_2d=True)
            z = np.ascontiguousarray(z[:, 0])
            vals.append(f"{nm} {20 * np.log10(max(np.sqrt((z ** 2).mean()), 1e-9)):.1f}dB")
        print(f"  {mic} の大きさ（先頭 120 秒）: {' → '.join(vals)}")

    if not has_csv:
        print("  （この条件の CSV はまだない。音声だけを見た）")

    # CSV を読む
    rows = {}
    times = {}
    with open(R / "f0" / cond / f"{conv}.csv") if has_csv else open(os.devnull) as f:
        head = next(f).strip() if has_csv else "conversationID,f0ID,speakerID,time,f0Val"
        if head != "conversationID,f0ID,speakerID,time,f0Val":
            print(f"  × 列名が違う: {head}"); ng += 1
        for line in f:
            c, fid, spk, t, v = line.rstrip("\n").split(",")
            if c != conv:
                print(f"  × 会話 ID が違う行がある: {c}"); ng += 1; break
            rows.setdefault(spk, []).append(float(v))
            times.setdefault(spk, []).append(float(t))
            if fid != f"{round(float(t) * 1000):08d}{spk}":
                print(f"  × f0ID が時刻と合わない: {fid} / {t} {spk}"); ng += 1; break

    if has_csv and set(rows) != set(mics):
        print(f"  × 話者がそろわない: CSV {sorted(rows)} / 音声 {sorted(mics)}"); ng += 1
    for spk, v in rows.items():
        a = np.array(v)
        t = np.array(times[spk])
        bad_n = len(a) != want.get(spk, -1)
        d = np.diff(t)
        bad_t = len(d) and (abs(d.min() - HOP) > 1e-9 or abs(d.max() - HOP) > 1e-9)
        voiced = a > 0
        out = ((a > 0) & ((a < 60) | (a > 700))).sum()
        out_pct = 100 * out / max(voiced.sum(), 1)
        bad_v = out_pct > 2.0
        print(f"  {spk}: {len(a):,} 行（音声から {want.get(spk)} 期待）"
              f"{' × 行数が合わない' if bad_n else ' ○'}"
              f"{' × 時刻が 10ms ごとでない' if bad_t else ''}"
              f"{f' × 探索範囲の外が {out_pct:.1f}%（多すぎる）' if bad_v else ''}"
              f" / 有声 {100 * voiced.mean():.1f}%"
              f" / 範囲の外 {out_pct:.2f}%"
              f" / 中央値 {np.median(a[voiced]) if voiced.any() else float('nan'):.1f}Hz")
        ng += bad_n + bad_t + bad_v

    # 音声のずれ（原音と処理後で時刻が保たれているか）: 先頭 60 秒で相互相関
    if cond != "orig":
        mic = sorted(mics)[0]
        x, _ = sf.read(path_16k(conv, mic), frames=SR * 60, dtype="float32", always_2d=True)
        y, _ = sf.read(R / "audio" / cond / f"{conv}_{mic}.wav", frames=SR * 60, dtype="float32", always_2d=True)
        x, y = np.ascontiguousarray(x[:, 0]), np.ascontiguousarray(y[:, 0])
        n = min(len(x), len(y))
        if n > SR:
            X = np.fft.rfft(x[:n] - x[:n].mean(), 2 * n)
            Y = np.fft.rfft(y[:n] - y[:n].mean(), 2 * n)
            cc = np.fft.irfft(X.conj() * Y, 2 * n)
            lag = int(np.argmax(np.abs(np.concatenate([cc[-SR:], cc[:SR + 1]])))) - SR
            print(f"  {mic} の時刻のずれ: {lag} 標本（{lag / SR * 1000:.1f}ms）{'○' if lag == 0 else ' × ずれている'}")
            ng += lag != 0
    print()

print("点検の結果:", "すべて問題なし" if ng == 0 else f"気になるところ {ng} 件")
