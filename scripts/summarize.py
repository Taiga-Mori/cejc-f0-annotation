"""できあがった F0 をまとめて、README に載せる数字と表を作る。
python summarize.py [並列数（既定 16）]
出力: results/summary.json、results/tables.md、results/per_conv.json

まとめること
- 規模: 会話・話者マイク・時間・フレーム数・有声の割合・CSV の大きさ
- 2 つの条件（原音 / 回り込み除去＋MossFormerGAN 上限 12dB）の食い違い
  （有声と無声の入れ替わり、両方が有声のフレームでの 20% を超えるずれ、細かいずれのセント）
- cejc.db の韻律ラベル（コア会話）との照合: アクセント句の末尾 0.2 秒で F0 が取れている割合
- 処理にかかった時間（回り込み除去の記録から）

CSV は合わせて 30GB を超えるので、値の列だけを cut で取り出して読む（会話ごとに並列）。
"""
import json
import os
import subprocess
import sys
import warnings
from multiprocessing import Pool
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from make16k import path_16k  # noqa: E402

R = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
OUT = Path(__file__).resolve().parent.parent / "results"   # 集計は git で管理するのでリポジトリ側に置く
DB = os.environ.get("CEJC_DB", "/n/work6/mori/Data/CEJC/cejc-rdb/cejc.db")
CONDS = ["orig", "bleedgan"]
HOP = 0.01
files = json.loads((R / "data/files.json").read_text())
convs = [c.strip() for c in open(R / "data/convs.txt")]
nproc = int(sys.argv[1]) if len(sys.argv) > 1 else 16


def read_vals(path):
    """CSV の f0Val の列だけを配列で読む。"""
    out = subprocess.run(["cut", "-d,", "-f5", str(path)], capture_output=True).stdout
    return np.fromstring(out[out.index(b"\n") + 1:], sep="\n", dtype=np.float32)


def frames_of(conv, cond):
    """話者ごとのフレーム数（音声の長さから。f0_extract.py と同じ数え方）。"""
    out = {}
    for mic in files[conv]["speaker_mics"]:
        p = path_16k(conv, mic) if cond == "orig" else R / "audio" / cond / f"{conv}_{mic}.wav"
        i = sf.info(p)
        out[mic] = int(i.frames / i.samplerate / HOP)
    return out


def work(conv):
    n_o, n_b = frames_of(conv, "orig"), frames_of(conv, "bleedgan")
    a_all = read_vals(R / "f0/orig" / f"{conv}.csv")
    b_all = read_vals(R / "f0/bleedgan" / f"{conv}.csv")
    res = {"conv": conv, "mics": len(n_o), "sec": files[conv]["sec"],
           "mic_sec": sum(x["sec"] for x in files[conv]["speaker_mics"].values()),
           "rows": {"orig": len(a_all), "bleedgan": len(b_all)}, "rows_expected": sum(n_o.values()),
           "bytes": {c: (R / "f0" / c / f"{conv}.csv").stat().st_size for c in CONDS}}
    res["rows_ok"] = len(a_all) == len(b_all) == sum(n_o.values())
    # 話者ごとに切り出して突き合わせる（マイクの長さが数ミリ秒違う会話では、
    # 回り込み除去がいちばん短いマイクに合わせるので、話者の境目がずれるのを防ぐ）
    pa = pb = 0
    xs, ys = [], []
    for mic in files[conv]["speaker_mics"]:
        ka, kb = n_o[mic], n_b[mic]
        m = min(ka, kb)
        xs.append(a_all[pa:pa + m])
        ys.append(b_all[pb:pb + m])
        pa += ka
        pb += kb
    a_cmp, b_cmp = np.concatenate(xs), np.concatenate(ys)
    a, b = a_all, b_all   # 条件ごとの集計は、それぞれの全フレームで
    va_all, vb_all = a > 0, b > 0
    a, b = a_cmp, b_cmp
    va, vb = a > 0, b > 0
    both = va & vb
    ratio = b[both] / a[both]
    gross = np.abs(ratio - 1) > 0.2
    cents = 1200 * np.log2(ratio[~gross]) if (~gross).any() else np.array([], np.float32)
    res["orig"] = {"frames": int(len(a_all)), "voiced": int(va_all.sum()),
                   "out_of_range": int(((a_all > 0) & ((a_all < 60) | (a_all > 700))).sum())}
    res["bleedgan"] = {"frames": int(len(b_all)), "voiced": int(vb_all.sum()),
                       "out_of_range": int(((b_all > 0) & ((b_all < 60) | (b_all > 700))).sum())}
    res["cmp"] = {"frames": int(len(a_cmp)), "swapped": int((va != vb).sum()), "both_voiced": int(both.sum()),
                  "gross": int(gross.sum()), "cent2_sum": float((cents.astype(np.float64) ** 2).sum()),
                  "cent_n": int(len(cents)),
                  "voiced_gained": int((~va & vb).sum()), "voiced_lost": int((va & ~vb).sum())}
    return res


def accent_phrase_end(core_n=20):
    """アクセント句の末尾 0.2 秒で F0 が取れている割合（cejc.db の segAP があるコア会話）。"""
    import sqlite3
    from collections import defaultdict
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    aps = defaultdict(list)
    for conv, spk, st, en in con.execute("select conversationID, speakerID, startTime, endTime from segAP"):
        aps[conv].append((spk, st, en))
    core = sorted(c for c in convs if c in aps)[:core_n]
    out = {"conversations": len(core), "list": core}
    for cond in CONDS:
        ok = tot = 0
        for conv in core:
            n = frames_of(conv, cond)
            v = read_vals(R / "f0" / cond / f"{conv}.csv")
            pos, byspk = 0, {}
            for mic, k in n.items():       # CSV は話者順・時刻順に並んでいる
                byspk[mic] = v[pos:pos + k]
                pos += k
            for spk, st, en in aps[conv]:
                f0 = byspk.get(spk)
                if f0 is None:
                    continue
                tot += 1
                ok += bool((f0[int(max(0, en - 0.2) / HOP):int(en / HOP)] > 0).any())
        out[cond] = {"phrases": tot, "with_f0_pct": round(100 * ok / max(tot, 1), 2)}
    return out


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    ready = [c for c in convs if all((R / "f0" / x / f"{c}.csv").exists() for x in CONDS)]
    print(f"集計する会話 {len(ready)}/{len(convs)}（並列 {nproc}）", flush=True)
    with Pool(nproc) as pool:
        per = pool.map(work, ready, chunksize=4)
    (OUT / "per_conv.json").write_text(json.dumps(per, ensure_ascii=False))

    res = {"conversations": len(per), "mics": sum(p["mics"] for p in per),
           "audio_hours": round(sum(p["mic_sec"] for p in per) / 3600, 1),
           "talk_hours": round(sum(p["sec"] for p in per) / 3600, 1),
           "rows_mismatch": [p["conv"] for p in per if not p["rows_ok"]]}
    for cond in CONDS:
        f = sum(p[cond]["frames"] for p in per)
        v = sum(p[cond]["voiced"] for p in per)
        o = sum(p[cond]["out_of_range"] for p in per)
        res[cond] = {"frames": f, "voiced_pct": round(100 * v / max(f, 1), 2),
                     "out_of_range_pct": round(100 * o / max(v, 1), 3),
                     "csv_gib": round(sum(p["bytes"][cond] for p in per) / 2**30, 1)}
    c = {k: sum(p["cmp"][k] for p in per) for k in per[0]["cmp"]}
    res["compare"] = {
        "frames": c["frames"],
        "swapped_pct": round(100 * c["swapped"] / max(c["frames"], 1), 2),
        "voiced_gained_pct": round(100 * c["voiced_gained"] / max(c["frames"], 1), 2),
        "voiced_lost_pct": round(100 * c["voiced_lost"] / max(c["frames"], 1), 2),
        "both_voiced_pct": round(100 * c["both_voiced"] / max(c["frames"], 1), 2),
        "gross_pct": round(100 * c["gross"] / max(c["both_voiced"], 1), 2),
        "fpe_cents": round(float(np.sqrt(c["cent2_sum"] / max(c["cent_n"], 1))), 1)}

    secs = audio = 0.0
    n_copy = 0
    for p in (R / "audio/bleed").glob("*_bleed_log.json"):
        d = json.loads(p.read_text())
        secs += d["sec"]
        audio += d["audio_sec"]
        n_copy += "skipped" in d
    res["bleed"] = {"cpu_hours": round(secs / 3600, 1), "rtf": round(secs / max(audio, 1), 3),
                    "copied_single_mic": n_copy}
    try:
        res["accent_phrase_end"] = accent_phrase_end()
    except Exception as e:
        res["accent_phrase_end"] = {"error": str(e)}
    (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))

    name = {"orig": "原音", "bleedgan": "回り込み除去＋GAN 上限12dB"}
    t = [f"会話 {res['conversations']}、話者マイク {res['mics']} 本、音声 {res['audio_hours']} 時間"
         f"（会話の長さの合計 {res['talk_hours']} 時間）", "",
         "| 条件 | フレーム数 | 有声の割合 | 探索範囲の外 | CSV の大きさ |", "|---|---|---|---|---|"]
    for cond in CONDS:
        d = res[cond]
        t.append(f"| {name[cond]} | {d['frames']:,} | {d['voiced_pct']}% | {d['out_of_range_pct']}% | {d['csv_gib']} GiB |")
    cm = res["compare"]
    t += ["", "**2 つの条件の食い違い**（原音を基準にした変化量。どちらが正しいという話ではない）", "",
          f"- 有声と無声が入れ替わったフレーム: {cm['swapped_pct']}%"
          f"（無声→有声 {cm['voiced_gained_pct']}%、有声→無声 {cm['voiced_lost_pct']}%）",
          f"- 両方が有声のフレーム: {cm['both_voiced_pct']}%。そのうち 20% を超えてずれるもの: {cm['gross_pct']}%",
          f"- 細かいずれ（20% 以内のずれの二乗平均平方根）: {cm['fpe_cents']} セント", "",
          f"**回り込み除去**: {res['bleed']['cpu_hours']} CPU時間、実時間比 {res['bleed']['rtf']}"
          f"（マイク 1 本で除去をかけなかった会話 {res['bleed']['copied_single_mic']} 件）"]
    a = res["accent_phrase_end"]
    if "error" not in a:
        t += ["", f"**アクセント句の末尾 0.2 秒で F0 が取れている割合**（cejc.db の segAP、コア {a['conversations']} 会話）", "",
              "| 条件 | 句の数 | F0 が取れた割合 |", "|---|---|---|"]
        for cond in CONDS:
            t.append(f"| {name[cond]} | {a[cond]['phrases']:,} | {a[cond]['with_f0_pct']}% |")
    if res["rows_mismatch"]:
        t += ["", f"行数が合わない会話: {res['rows_mismatch']}"]
    (OUT / "tables.md").write_text("\n".join(t) + "\n")
    print("\n".join(t))
