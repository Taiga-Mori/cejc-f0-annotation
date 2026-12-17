"""標本化周波数やチャンネル数がそろっていない音声を、16kHz モノラルに直しておく。
python make16k.py [会話ID...]  → <作業場所>/audio/orig16k/<会話>_IC0N.wav

CEJC の話者マイクは 16kHz モノラルが 1595 本、44.1kHz ステレオが 188 本、16kHz ステレオが 3 本。
そろっていないものだけをここで直し、あとの処理（回り込み除去・F0）はすべて 16kHz モノラルを入力にする。
チャンネルは 1 つ目を使う（とらのすけの回り込み除去と同じ扱い）。標本化周波数は resample_poly で落とす。
"""
import json
import os
import sys
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
SR = 16000
files = json.loads((WORK / "data/files.json").read_text())
out_dir = WORK / "audio/orig16k"
out_dir.mkdir(parents=True, exist_ok=True)


def needs(info):
    return info["sr"] != SR or info["channels"] != 1


def path_16k(conv, mic):
    """16kHz モノラルの音声の場所。直す必要がなければ元のファイル。"""
    info = files[conv]["speaker_mics"][mic]
    return out_dir / f"{conv}_{mic}.wav" if needs(info) else Path(info["path"])


def run(conv):
    for mic, info in files[conv]["speaker_mics"].items():
        if not needs(info):
            continue
        dst = out_dir / f"{conv}_{mic}.wav"
        if dst.exists():
            continue
        tmp = dst.with_suffix(".part.wav")
        x, sr = sf.read(info["path"], dtype="float32", always_2d=True)
        x = np.ascontiguousarray(x[:, 0])
        if sr != SR:
            g = gcd(sr, SR)
            x = resample_poly(x, SR // g, sr // g).astype(np.float32)
        peak = float(np.abs(x).max())
        if peak > 0.999:
            x = x * (0.999 / peak)
        sf.write(tmp, x, SR, subtype="PCM_16")
        tmp.rename(dst)
        print(f"16K_OK {conv}_{mic} {sr}Hz {info['channels']}ch → 16000Hz 1ch {len(x) / SR / 60:.1f}分", flush=True)


if __name__ == "__main__":
    convs = sys.argv[1:] or sorted(files)
    for c in convs:
        run(c)
    print("MAKE16K_DONE", len(convs), flush=True)
