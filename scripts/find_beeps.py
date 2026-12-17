"""匿名化でビープに差し替えられた箇所のある会話を数え上げる。
  python find_beeps.py → <作業場所>/results/beep_convs.txt（会話 ID が 1 行ずつ）

CEJC の公開版では、個人が特定できる言い方の音声が 1000Hz の純音に差し替えてある。
転記では、タグの中身がモーラ数ぶんの全角 ＊ になっている（(R ＊＊＊) など。(N …) ではない）。
  (R ＊＊＊)  仮名化        339 箇所
  (S ＊)     歌（著作権）   50 箇所
  (M ＊) (D ＊)              22 箇所
ビープであることは C001_007 の IC05・1432.047〜1435.753 秒で確かめた。1000Hz の
正弦波で振幅も一定。F0 は 0（harvest の上限 700Hz を超えるので無声扱い）、強度は
52.65dB のまま 1 フレームも動かない。

このリストは会話単位。ビープの区間だけ差し替えることはできない。回り込み除去は
会話を通して適応するフィルタで、ビープはその話者のマイクだけでなく同じ会話の
他マイクにも回り込んで入っているため、作り直すなら会話ごとになる。
"""
import os
import re
from pathlib import Path

CEJC = Path(os.environ.get("CEJC_ROOT", "/n/rd3/CEJC/data"))
OUT = Path(__file__).resolve().parent.parent / "results"   # git で管理するのでリポジトリ側に置く

convs, spots, mora = [], 0, 0
for p in sorted(CEJC.glob("*/*/*-transUnit.csv")):
    hit = [l for l in p.open(encoding="cp932", errors="replace") if "＊" in l]
    if not hit:
        continue
    convs.append(p.name.replace("-transUnit.csv", ""))
    spots += len(hit)
    mora += sum(len(m) for l in hit for m in re.findall(r"＊+", l))

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "beep_convs.txt").write_text("".join(c + "\n" for c in convs))
print(f"ビープのある会話 {len(convs)}、箇所 {spots}、モーラ数 {mora}")
