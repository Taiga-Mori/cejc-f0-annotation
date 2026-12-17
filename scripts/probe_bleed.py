"""回り込み除去の時間とメモリを 1 会話で測る（分割幅を決めるため）。"""
import resource, sys, time, os
import numpy as np, soundfile as sf
sys.path.insert(0, os.environ.get("BLEED_LIB", "/n/work6/mori/tranosuke-eval/c5/bleed_prefix_snapshot"))
from maai_bleed import process_session
paths = sorted(sys.argv[2:])
sec = float(sys.argv[1])
mics = [sf.read(p, dtype="float64", frames=int(sec*16000))[0] for p in paths]
mics = [m[:, 0] if m.ndim > 1 else m for m in mics]
t0 = time.perf_counter()
out, log = process_session(mics, 16000)
dt = time.perf_counter() - t0
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
print(f"PROBE 本数={len(mics)} 長さ={len(mics[0])/16000:.0f}秒 時間={dt:.1f}秒 実時間比={dt/(len(mics[0])/16000):.3f} ピークメモリ={rss:.1f}GiB", flush=True)
