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

ROOT = Path("/n/rd3/CEJC/data")
WORK = Path(os.environ.get("F0_WORK", "/n/work6/mori/cejc-f0-annotation"))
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
    sec = (p.stat().st_size - 44) / 32000.0
    (c["mics"] if m["mic"].isdigit() else c["fixed"])[mic] = {"path": str(p), "sec": round(sec, 3)}

out = {}
for conv in sorted(convs):
    c = convs[conv]
    out[conv] = {"speaker_mics": dict(sorted(c["mics"].items())), "fixed_mics": dict(sorted(c["fixed"].items())),
                 "sec": round(max([v["sec"] for v in {**c["mics"], **c["fixed"]}.values()] or [0]), 3)}
WORK.mkdir(parents=True, exist_ok=True)
(WORK / "data").mkdir(exist_ok=True)
(WORK / "data/files.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))

n_mic = sum(len(v["speaker_mics"]) for v in out.values())
h_mic = sum(x["sec"] for v in out.values() for x in v["speaker_mics"].values()) / 3600
n_fix = sum(len(v["fixed_mics"]) for v in out.values())
h_fix = sum(x["sec"] for v in out.values() for x in v["fixed_mics"].values()) / 3600
print(f"会話 {len(out)}、話者マイク {n_mic} 本 {h_mic:.1f} 時間、据え置き {n_fix} 本 {h_fix:.1f} 時間")
print("使わなかったファイル:", skipped)
