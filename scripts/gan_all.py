"""回り込み除去のあとに MossFormerGAN（上限 12dB の混ぜ戻しつき）をかける。GPU が要る。
SHARD=i/n CUDA_VISIBLE_DEVICES=g python gan_all.py
  入力: <作業場所>/audio/bleed/*.wav、出力: <作業場所>/audio/bleedgan/*.wav（16kHz モノラル PCM16）
混ぜ戻し: y = 強調後 + 10^(−12/20) × 入力（= 回り込み除去の出力）。雑音は最大 12dB までしか下がらない。
ClearerVoice-Studio の公式の呼び方（ClearVoice(task='speech_enhancement', ...) → cv(input_path=..., online_write=False)）。
10 秒を超える音声は ClearVoice が内部で 10 秒窓・7.5 秒ずらしに区切って処理する。
"""
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
LIMIT_DB = 12.0
MODEL = "MossFormerGAN_SE_16K"

work = Path(os.environ.get("CLEARVOICE_WORK", "/n/work6/mori/tranosuke-eval/envs/clearvoice_work"))  # 重みはここの checkpoints/ にある（初回は自動で落ちてくる）
os.chdir(work)
from clearvoice import ClearVoice  # noqa: E402
import clearvoice.networks as _N  # noqa: E402

_N.SpeechModel.get_free_gpu = lambda self: 0  # CUDA_VISIBLE_DEVICES で 1 枚だけ見せているときの対策
cv = ClearVoice(task="speech_enhancement", model_names=[MODEL])

src_dir, out_dir = WORK / "audio/bleed", WORK / "audio/bleedgan"
out_dir.mkdir(parents=True, exist_ok=True)
# 回り込み除去は音声を書きながら進むので、会話の記録（_bleed_log.json）ができたものだけを相手にする
srcs = [p for p in sorted(src_dir.glob("*.wav"))
        if (src_dir / f"{p.stem.rsplit('_IC', 1)[0]}_bleed_log.json").exists()]
if os.environ.get("SHARD"):
    i, n = map(int, os.environ["SHARD"].split("/"))
    srcs = srcs[i::n]
g = 10 ** (-LIMIT_DB / 20)
for src in srcs:
    dst = out_dir / src.name
    if dst.exists():
        continue
    tmp = dst.with_suffix(".part.wav")
    t0 = time.perf_counter()
    y = cv(input_path=str(src), online_write=False)
    y = np.asarray(y.cpu() if hasattr(y, "cpu") else y, dtype=np.float32).squeeze()
    x, sr = sf.read(src, dtype="float32")
    assert sr == 16000
    y = np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]
    z = y + g * x
    peak = float(np.abs(z).max())
    if peak > 0.999:
        z *= 0.999 / peak
    sf.write(tmp, z, 16000, subtype="PCM_16")
    tmp.rename(dst)   # 途中で落ちた中途半端な出力を「済み」と見なさないように、書き終えてから置く
    dt = time.perf_counter() - t0
    print(f"GAN_OK {src.name} {len(x) / 16000 / 60:.1f}分 {dt:.0f}秒 実時間比 {dt / (len(x) / 16000):.3f}", flush=True)
print("GAN_SHARD_DONE", os.environ.get("SHARD", "0/1"), len(srcs), flush=True)
