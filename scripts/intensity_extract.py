"""10ms ごとの強度（dB）を求めて CSV にする。python intensity_extract.py <条件 orig|bleedgan> [会話ID...]
  条件 orig:     CEJC の元の音声（16kHz モノラルにそろえたもの）
  条件 bleedgan: 回り込み除去 → MossFormerGAN（上限 12dB）をかけた音声
  出力: <作業場所>/intensity/<条件>/<会話>.csv（列 conversationID,intensityID,speakerID,time,intensityVal）

強度は Praat（parselmouth）の Intensity。minimum_pitch=100Hz を全話者一律に使う（subtract_mean=True）。
minimum_pitch は窓の長さを決める唯一のつまみで、窓長 = 6.4/minimum_pitch = 64ms、
Praat が「実効」と呼ぶ平滑化の幅はその半分の 32ms。話者ごとに変えると窓長も話者ごとに変わり、
強度の時間変化を話者間で比べられなくなるため、一律にそろえる（EXPERIMENT_LOG.md 参照）。

行とフレームの刻みは f0_extract.py と完全にそろえる（同じ会話の F0 の CSV と 1 対 1 で並ぶ）。
Praat のフレームは中央寄せされて 10ms の格子に載らない。読み出す位置をずらしても、最初のフレームは
必ず (64ms + r)/2 すなわち 32〜37ms の間に来るので、10ms の格子には最小 2ms までしか近づけない。
そこで細かい刻み（STEP=2ms）で求めてから 10ms の格子へ線形で補間する。窓が 64ms あるので、
この補間による誤差は 0.01dB 未満（time_step を 10ms にして補間すると平均 0.26dB、最大 6.07dB ずれる）。
計算は実時間の約 6000 倍速なので、刻みを細かくしても所要時間は変わらない。

出力は f0_extract.py の CSV と同じ形にそろえる。行・時刻・話者の並びは完全に一致し、値は必ず
小数 2 桁の数で、nan は書かない。録音の先頭と末尾は窓が収まらず値が出ないので、Praat の下限である
-300.00 を書く（1 本につき前後 3 フレームほど）。完全な無音のところも同じ -300.00 になる。
intensityID は F0 の f0ID と同じ作り（ミリ秒 8 桁 + マイク名、例 00000130IC01）。
"""
import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
sys.path.insert(0, os.environ.get("PMLIB") or str(Path(__file__).resolve().parent.parent / "envs/pmlib"))
import numpy as np  # noqa: E402
import parselmouth  # noqa: E402
import soundfile as sf  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from make16k import path_16k  # noqa: E402  16kHz モノラルにそろえた音声の場所

WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
SR, HOP = 16000, 0.01
BLOCK, PAD = 300.0, 0.5        # 区切りの長さと、前後に付ける余白（窓の半分 32ms より十分大きく取る）
MIN_PITCH = 100.0              # 全話者一律。窓長 6.4/100 = 64ms
STEP = 0.002                   # Praat に求めさせる刻み。10ms 格子へ補間する前の細かさ
FLOOR = -300.0                 # Praat が無音に与える下限。窓が収まらないフレームにもこれを書く

cond = sys.argv[1]
files = json.loads((WORK / "data/files.json").read_text())
out_dir = WORK / "intensity" / cond
out_dir.mkdir(parents=True, exist_ok=True)


def src_path(conv, mic):
    if cond == "orig":
        return path_16k(conv, mic)
    return WORK / "audio" / cond / f"{conv}_{mic}.wav"


def intensity_of(path):
    """ファイル全体の強度（10ms ごと、dB）。区切って処理し、10ms の格子にそろえてつなぐ。"""
    n = sf.info(path).frames
    nfr = int(n / SR / HOP)            # 格子の数（最後の端数は切り捨て。f0_extract.py と同じ）
    out = np.full(nfr, FLOOR, np.float32)   # 窓が収まらないところは Praat の下限のまま残す
    step = int(BLOCK / HOP)
    for b0 in range(0, nfr, step):
        b1 = min(nfr, b0 + step)
        s = int(round((b0 * HOP - PAD) * SR))
        e = int(round((b1 * HOP + PAD) * SR))
        s_read = max(0, s)
        x, _ = sf.read(path, start=s_read, frames=min(e, n) - s_read, dtype="float64", always_2d=True)
        x = np.ascontiguousarray(x[:, 0])
        t_off = s_read / SR            # この切り出しの先頭が録音全体の何秒目か
        snd = parselmouth.Sound(x, sampling_frequency=SR)
        if snd.duration <= 6.4 / MIN_PITCH:
            continue                   # 窓より短い切れ端は値が出ない
        it = snd.to_intensity(minimum_pitch=MIN_PITCH, time_step=STEP, subtract_mean=True)
        xs = np.asarray(it.xs()) + t_off
        vs = np.asarray(it.values[0])
        ok = ~np.isnan(vs)
        if not ok.any():
            continue
        grid = np.arange(b0, b1) * HOP
        inside = (grid >= xs[ok][0]) & (grid <= xs[ok][-1])   # 窓が収まる範囲の外は下限のまま
        out[b0:b1][inside] = np.interp(grid[inside], xs[ok], vs[ok]).astype(np.float32)
    return out


def run(conv):
    mics = files[conv]["speaker_mics"]
    if not mics:
        return
    dst = out_dir / f"{conv}.csv"
    tmp = dst.with_suffix(".part")
    t0, rows = time.perf_counter(), 0
    with open(tmp, "w") as f:
        f.write("conversationID,intensityID,speakerID,time,intensityVal\n")
        for mic in mics:
            v = intensity_of(src_path(conv, mic))
            ms = (np.arange(len(v)) * round(HOP * 1000)).astype(np.int64)
            f.write("".join(
                f"{conv},{m:08d}{mic},{mic},{m / 1000:.3f},{x:.2f}\n" for m, x in zip(ms, v)))
            rows += len(v)
    tmp.rename(dst)
    print(f"INT_OK {cond} {conv} {len(mics)}本 {rows}行 {time.perf_counter() - t0:.0f}秒", flush=True)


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
    print("INT_BATCH_DONE", cond, len(convs), flush=True)
