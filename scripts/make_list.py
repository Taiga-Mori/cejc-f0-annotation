"""CEJC の音声の一覧を作る。python make_list.py → <作業場所>/data/files.json

話者ごとの IC レコーダ（IC01〜IC15）と据え置き（IC0A・IC0B）を分けて数える。
会話 ID はファイル名から取る（W007_004a のように 1 セッションが複数の会話に分かれる場合がある）。
末尾が ef のファイル（5 本）は、同じ会話に通常版があるので使わない。
"""
import json
import os
import re
from collections import defaultdict
from pathlib import Path

import soundfile as sf

ROOT = Path(os.environ.get("CEJC_ROOT", "/n/rd3/CEJC/data"))
WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
PAT = re.compile(r"^(?P<conv>[A-Z]\d{3}_\d{3}[a-z]?)_IC(?P<mic>[0-9A-Z]{2})\.wav$")

convs = defaultdict(lambda: {"mics": {}, "fixed": {}})
skipped = []
for p in sorted(ROOT.glob("*/*/*_IC*.wav")):
    m = PAT.match(p.name)
    if not m:
        skipped.append(p.name)
        continue
    mic = "IC" + m["mic"]
    c = convs[m["conv"]]
    i = sf.info(p)   # CEJC の音声は 16kHz モノラルのものと 44.1kHz ステレオのものが混ざっている
    (c["mics"] if m["mic"].isdigit() else c["fixed"])[mic] = {
        "path": str(p), "sec": round(i.frames / i.samplerate, 3), "sr": i.samplerate, "channels": i.channels}

out = {}
for conv in sorted(convs):
    c = convs[conv]
    out[conv] = {"speaker_mics": dict(sorted(c["mics"].items())), "fixed_mics": dict(sorted(c["fixed"].items())),
                 "sec": round(max([v["sec"] for v in {**c["mics"], **c["fixed"]}.values()] or [0]), 3)}
WORK.mkdir(parents=True, exist_ok=True)
(WORK / "data").mkdir(exist_ok=True)
(WORK / "data/files.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))

order = sorted((c for c, v in out.items() if v["speaker_mics"]), key=lambda c: -out[c]["sec"])
(WORK / "data/convs.txt").write_text("".join(c + "\n" for c in order))

n_mic = sum(len(v["speaker_mics"]) for v in out.values())
h_mic = sum(x["sec"] for v in out.values() for x in v["speaker_mics"].values()) / 3600
n_fix = sum(len(v["fixed_mics"]) for v in out.values())
h_fix = sum(x["sec"] for v in out.values() for x in v["fixed_mics"].values()) / 3600
print(f"会話 {len(out)}、話者マイク {n_mic} 本 {h_mic:.1f} 時間、据え置き {n_fix} 本 {h_fix:.1f} 時間")
from collections import Counter
fmt = Counter((x["sr"], x["channels"]) for v in out.values() for x in v["speaker_mics"].values())
print("話者マイクの形式（標本化周波数, チャンネル数）:", dict(sorted(fmt.items())))
hours = {}
for v in out.values():
    for x in v["speaker_mics"].values():
        hours[(x["sr"], x["channels"])] = hours.get((x["sr"], x["channels"]), 0) + x["sec"] / 3600
print("形式ごとの時間:", {k: round(v, 1) for k, v in sorted(hours.items())})
mixed = [c for c, v in out.items() if len({(x["sr"], x["channels"]) for x in v["speaker_mics"].values()}) > 1]
print("1 つの会話の中で形式が混ざっているもの:", mixed)
print("使わなかったファイル:", skipped)
