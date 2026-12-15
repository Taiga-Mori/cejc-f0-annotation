"""できあがった F0 をまとめて、README に載せる数字と表を作る。python summarize.py
出力: results/summary.json、results/tables.md
- 規模: 会話・話者マイク・時間・フレーム数・CSV の大きさ
- 2 つの条件（原音 / 回り込み除去＋MossFormerGAN 上限 12dB）の比べ:
  有声の割合、両方が有声のフレームでの食い違い（大外し率・細かいずれのセント）、有声・無声の食い違い
- cejc.db の韻律ラベル（コア 52 会話）との照合: アクセント句の末尾 0.2 秒で F0 が取れている割合
- 処理にかかった時間（回り込み除去の記録から）
"""
import json
import os
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

R = Path(os.environ.get("F0_WORK", "/n/work6/mori/cejc-f0-annotation"))
DB = "/n/work6/mori/Data/CEJC/cejc-rdb/cejc.db"
CONDS = ["orig", "bleedgan"]
files = json.loads((R / "data/files.json").read_text())
convs = [c.strip() for c in open(R / "data/convs.txt")]


def read_csv(cond, conv):
    """その会話の F0 を {話者: 配列} で返す。"""
    out = defaultdict(list)
    with open(R / "f0" / cond / f"{conv}.csv") as f:
        next(f)
        for line in f:
            _, _, spk, _, val = line.rstrip("\n").split(",")
            out[spk].append(float(val))
    return {k: np.array(v, np.float32) for k, v in out.items()}


res = {"conversations": len(convs), "mics": sum(len(files[c]["speaker_mics"]) for c in convs),
       "audio_hours": round(sum(x["sec"] for c in convs for x in files[c]["speaker_mics"].values()) / 3600, 1)}

# 条件ごとの規模と有声の割合、2 条件の食い違い
acc = {c: np.zeros(2) for c in CONDS}          # [フレーム, 有声フレーム]
diff = np.zeros(5)                             # [比べたフレーム, 有声/無声の食い違い, 両方有声, 大外し, セントの二乗和]
size = {c: 0 for c in CONDS}
for conv in convs:
    got = {}
    for cond in CONDS:
        p = R / "f0" / cond / f"{conv}.csv"
        if not p.exists():
            continue
        size[cond] += p.stat().st_size
        got[cond] = read_csv(cond, conv)
        for v in got[cond].values():
            acc[cond] += [len(v), (v > 0).sum()]
    if len(got) == 2:
        for spk, a in got["orig"].items():
            b = got["bleedgan"].get(spk)
            if b is None:
                continue
            n = min(len(a), len(b))
            a, b = a[:n], b[:n]
            va, vb = a > 0, b > 0
            both = va & vb
            ratio = b[both] / a[both]
            gross = np.abs(ratio - 1) > 0.2
            cents = 1200 * np.log2(ratio[~gross]) if (~gross).any() else np.array([])
            diff += [n, (va != vb).sum(), both.sum(), gross.sum(), (cents ** 2).sum()]

for cond in CONDS:
    n, v = acc[cond]
    res[cond] = {"frames": int(n), "voiced_pct": round(100 * v / max(n, 1), 2),
                 "csv_gib": round(size[cond] / 2**30, 1)}
res["compare"] = {"frames": int(diff[0]), "vde_pct": round(100 * diff[1] / max(diff[0], 1), 2),
                  "both_voiced_pct": round(100 * diff[2] / max(diff[0], 1), 2),
                  "gpe_pct": round(100 * diff[3] / max(diff[2], 1), 2),
                  "fpe_cents": round(float(np.sqrt(diff[4] / max(diff[2] - diff[3], 1))), 1)}

# 回り込み除去にかかった時間
secs, audio = 0.0, 0.0
for p in (R / "audio/bleed").glob("*_bleed_log.json"):
    d = json.loads(p.read_text())
    secs += d["sec"]
    audio += d["audio_sec"]
res["bleed_cpu_hours"] = round(secs / 3600, 1)
res["bleed_rtf"] = round(secs / max(audio, 1), 3)

# コア会話の韻律ラベルとの照合: アクセント句の末尾 0.2 秒で F0 が取れている割合
try:
    import sqlite3
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    aps = defaultdict(list)
    for conv, spk, st, en in con.execute("select conversationID, speakerID, startTime, endTime from segAP"):
        aps[conv].append((spk, st, en))
    core = [c for c in convs if c in aps]
    random.Random(0).shuffle(core)
    core = core[:20]                      # 20 会話で足りる（全部だと読み込みが長い）
    ap_res = {}
    for cond in CONDS:
        ok = tot = 0
        for conv in core:
            p = R / "f0" / cond / f"{conv}.csv"
            if not p.exists():
                continue
            v = read_csv(cond, conv)
            for spk, st, en in aps[conv]:
                f0 = v.get(spk)
                if f0 is None:
                    continue
                s, e = int(max(0, en - 0.2) / 0.01), int(en / 0.01)
                tot += 1
                ok += bool((f0[s:e] > 0).any())
        ap_res[cond] = {"phrases": tot, "with_f0_pct": round(100 * ok / max(tot, 1), 2)}
    res["accent_phrase_end"] = {"conversations": len(core), **ap_res}
except Exception as e:                    # 韻律ラベルが読めなくても、ほかの数字は残す
    res["accent_phrase_end"] = {"error": str(e)}

(R / "results").mkdir(exist_ok=True)
(R / "results/summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))

t = ["| 条件 | フレーム数 | 有声の割合 | CSV の大きさ |", "|---|---|---|---|"]
name = {"orig": "原音", "bleedgan": "回り込み除去＋GAN 上限12dB"}
for cond in CONDS:
    d = res[cond]
    t.append(f"| {name[cond]} | {d['frames']:,} | {d['voiced_pct']}% | {d['csv_gib']} GiB |")
c = res["compare"]
t += ["", "2 つの条件の食い違い（原音を基準にした変化量。良し悪しではない）", "",
      f"- 有声・無声の判定が食い違うフレーム: {c['vde_pct']}%",
      f"- 両方が有声のフレーム: {c['both_voiced_pct']}%、そのうち 20% を超えてずれるもの: {c['gpe_pct']}%",
      f"- 細かいずれ（20% 以内のずれの二乗平均平方根）: {c['fpe_cents']} セント"]
if "with_f0_pct" in str(res["accent_phrase_end"]):
    a = res["accent_phrase_end"]
    t += ["", f"アクセント句の末尾 0.2 秒で F0 が取れている割合（コア {a['conversations']} 会話、cejc.db の segAP）", "",
          "| 条件 | 句の数 | F0 が取れた割合 |", "|---|---|---|"]
    for cond in CONDS:
        t.append(f"| {name[cond]} | {a[cond]['phrases']:,} | {a[cond]['with_f0_pct']}% |")
(R / "results/tables.md").write_text("\n".join(t) + "\n")
print(json.dumps(res, ensure_ascii=False, indent=1))
