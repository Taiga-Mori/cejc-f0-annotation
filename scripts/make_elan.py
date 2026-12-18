"""F0 と強度を ELAN で目で見られる形に書き出す。
  python make_elan.py <会話ID> [--prefix <ELAN で開くときのフォルダ>]
  例: python make_elan.py C002_003

<作業場所>/elan/<会話>/ に、ELAN で開くもの一式を作る。**両方の条件**（orig と bleedgan）の
音声と F0・強度を入れるので、同じ画面で聞き比べ・見比べができる。

ELAN には 2 とおりの道があり、両方そろえる（マニュアル「The Timeseries Viewer」）。
  A. Praat の .PitchTier・.IntensityTier … 公式に対応している形式。マイク × 条件ごとに 1 本ずつ。
     Edit > Linked Files > Linked Secondary Files で足すだけでよく、列の指定も要らない。
  B. CSV + _tsconf.xml + .pfsx     … 全部を 1 枚の CSV にまとめ、表示の設定まで書いておく道。
     うまくいけば .eaf を開いた時点で並んで出る。.tsconf の書式は公式には文書化されていない
     （ELAN 7.0 のソースを読んだ人の報告にならっている）ので、効かなければ A を使う。

CEJC の転記（-transUnit.eaf）を下敷きにするので、注釈レイヤーと並べて見られる。
動画は重いので外す。段（パネル）は「マイクごとに F0 と強度の 2 段」に組み、
同じ段に orig と bleedgan を重ねて比べられるようにする。

--prefix は、ELAN で開くときにこのフォルダが置かれる場所（例 /Users/mori/elan/C002_003）。
手元の Mac などに移してから開くなら渡す。省けば、今作る場所をそのまま書く。
"""
import csv
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from urllib.request import pathname2url

CEJC = Path(os.environ.get("CEJC_ROOT", "/n/rd3/CEJC/data"))
WORK = Path(os.environ.get("F0_WORK") or Path(__file__).resolve().parent.parent)
XSI = "http://www.w3.org/2001/XMLSchema-instance"
CONDS = ("orig", "bleedgan")
# 目盛りの範囲。F0 の無声 0 と、強度の下限 -300 は下にはみ出させて、見たいところを広く使う
RANGE = {"f0": (0.0, 400.0, "Hz"), "int": (30.0, 90.0, "dB")}
LABEL = {"f0": "F0", "int": "強度"}


def tier_text(kind, xmax, points):
    """Praat の PitchTier / IntensityTier（テキスト形式）を組み立てる。"""
    cls = "PitchTier" if kind == "f0" else "IntensityTier"
    out = ['File type = "ooTextFile"', f'Object class = "{cls}"', "",
           "xmin = 0 ", f"xmax = {xmax} ", f"points: size = {len(points)} "]
    for i, (t, v) in enumerate(points, 1):
        out += [f"points [{i}]:", f"    number = {t} ", f"    value = {v} "]
    return "\n".join(out) + "\n"


def read_csv(path):
    """会話 1 件ぶんの CSV を {マイク: [(秒, 値), ...]} にして返す。"""
    per = {}
    with open(path) as f:
        next(f)
        for line in f:
            _, _, mic, t, v = line.rstrip("\n").split(",")
            per.setdefault(mic, []).append((t, v))
    return per


def main():
    conv = sys.argv[1]
    prefix = sys.argv[sys.argv.index("--prefix") + 1].rstrip("/") if "--prefix" in sys.argv else None
    out = WORK / "elan" / conv
    out.mkdir(parents=True, exist_ok=True)
    base = prefix or str(out)

    def url(name):            # ELAN が書く形に合わせた file:// の URL
        return "file://" + pathname2url(f"{base}/{name}")

    # data[条件][種類][マイク] = [(秒, 値), ...]
    data = {c: {"f0": read_csv(WORK / "f0" / c / f"{conv}.csv"),
                "int": read_csv(WORK / "intensity" / c / f"{conv}.csv")} for c in CONDS}
    mics = sorted(data["orig"]["f0"])
    nfr = min(len(data[c][k][m]) for c in CONDS for k in ("f0", "int") for m in mics)
    xmax = data["orig"]["f0"][mics[0]][nfr - 1][0]
    print(f"{conv}  マイク {' '.join(mics)}、{xmax} 秒、1 本あたり {nfr} フレーム（短いほうに合わせる）")

    # ---- A. Praat の PitchTier / IntensityTier ------------------------------
    links = []
    for mic in mics:
        for cond in CONDS:
            for kind, skip in (("f0", "0.00"), ("int", "-300.00")):
                # F0 は無声（0）に、強度は下限（-300）に点を打たない。線が無駄に底を這わないように
                pts = [(t, v) for t, v in data[cond][kind][mic][:nfr] if v != skip]
                ext = "PitchTier" if kind == "f0" else "IntensityTier"
                name = f"{conv}_{mic}_{cond}_{kind}.{ext}"
                (out / name).write_text(tier_text(kind, xmax, pts))
                links.append((name, "text/plain"))
                print(f"  {mic} {cond:8s} {ext:13s} {len(pts)} 点")

    # ---- B. 1 枚の CSV ------------------------------------------------------
    cols = [(m, c, k) for m in mics for k in ("f0", "int") for c in CONDS]
    names = [f"{m}_{c}_{k}" for m, c, k in cols]
    csv_name = f"{conv}_ts.csv"
    with open(out / csv_name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["#time"] + names)      # 見出しの行は # で始める（ELAN はその行を読み飛ばす）
        src = [data[c][k][m] for m, c, k in cols]
        for i in range(nfr):
            w.writerow([src[0][i][0]] + [s[i][1] for s in src])
    print(f"  {csv_name}: {nfr} 行 × {len(names) + 1} 列")

    # ---- B. _tsconf.xml -----------------------------------------------------
    ts = ET.Element("timeseries", {"date": datetime.now().isoformat(timespec="seconds"), "version": "1.0"})
    tsrc = ET.SubElement(ts, "tracksource", {"sample-type": "Discontinuous Rate",
                                             "source-url": url(csv_name), "time-column": "0"})
    ET.SubElement(tsrc, "property", {"key": "provider",
                                     "value": "mpi.eudico.client.annotator.timeseries.csv.CSVServiceProvider"})
    for i, ((mic, cond, kind), name) in enumerate(zip(cols, names), 1):   # 列の番号は 0 から。0 列目は時刻
        lo, hi, unit = RANGE[kind]
        tr = ET.SubElement(tsrc, "track", {"derivative": "0", "name": name})
        ET.SubElement(tr, "property", {"key": "detect-range", "value": "false"})
        ET.SubElement(ET.SubElement(tr, "sample-position"), "pos", {"col": str(i), "row": "0"})
        ET.SubElement(tr, "description").text = f"{LABEL[kind]}（{mic}、{cond}）"
        ET.SubElement(tr, "units").text = unit
        ET.SubElement(tr, "range", {"max": f"{hi:.1f}", "min": f"{lo:.1f}"})
    ET.indent(ts)
    tsconf_name = f"{conv}_tsconf.xml"
    ET.ElementTree(ts).write(out / tsconf_name, encoding="UTF-8", xml_declaration=True)

    # ---- B. .pfsx（段の組み方）---------------------------------------------
    # マイクごとに F0 の段と強度の段。同じ段に orig と bleedgan を重ねる
    panels = [[f"{m}_{c}_{k}" for c in CONDS] for m in mics for k in ("f0", "int")]
    ET.register_namespace("xsi", XSI)
    pf = ET.Element("preferences", {"version": "1.1", f"{{{XSI}}}noNamespaceSchemaLocation":
                                    "http://www.mpi.nl/tools/elan/Prefs_v1.1.xsd"})
    ET.SubElement(ET.SubElement(pf, "pref", {"key": "TimeSeriesViewer.NumberOfPanels"}),
                  "Int").text = str(len(panels))
    for i, group in enumerate(panels):
        pl = ET.SubElement(pf, "prefList", {"key": f"TimeSeriesViewer.Panel-{i}"})
        for name in group:
            ET.SubElement(pl, "String").text = name
    ET.indent(pf)
    ET.ElementTree(pf).write(out / f"{conv}.pfsx", encoding="UTF-8", xml_declaration=True)
    print(f"  段の組み方: {len(panels)} 段 " + "、".join("+".join(g) for g in panels))

    # ---- 音声を写す（両方の条件）-------------------------------------------
    srcdir = next(CEJC.glob(f"*/*/{conv}-transUnit.eaf")).parent
    media = []
    for mic in mics:
        for cond in CONDS:
            name = f"{conv}_{mic}_{cond}.wav"
            if not (out / name).exists():
                shutil.copy2(srcdir / f"{conv}_{mic}.wav" if cond == "orig"
                             else WORK / "audio" / cond / f"{conv}_{mic}.wav", out / name)
            media.append(name)

    # ---- .eaf（CEJC の転記を下敷きに、音声とリンクを差し替える）------------
    ET.register_namespace("xsi", XSI)
    doc = ET.parse(srcdir / f"{conv}-transUnit.eaf")
    head = doc.getroot().find("HEADER")
    for md in list(head.findall("MEDIA_DESCRIPTOR")):
        head.remove(md)        # 元の参照（動画を含む）は外し、写した音声だけを並べ直す
    for i, name in enumerate(media):
        head.insert(i, ET.Element("MEDIA_DESCRIPTOR", {
            "MEDIA_URL": url(name), "MIME_TYPE": "audio/x-wav", "RELATIVE_MEDIA_URL": f"./{name}"}))
    for i, (name, mime) in enumerate([(csv_name, "text/plain"), (tsconf_name, "text/xml")] + links):
        head.insert(len(media) + i, ET.Element("LINKED_FILE_DESCRIPTOR", {
            "LINK_URL": url(name), "MIME_TYPE": mime, "RELATIVE_LINK_URL": f"./{name}",
            "TIME_ORIGIN": "0", "ASSOCIATED_WITH": url(media[0])}))
    doc.write(out / f"{conv}.eaf", encoding="UTF-8", xml_declaration=True)

    print(f"\n{out} に書いた（{sum(f.stat().st_size for f in out.iterdir()) / 2**20:.0f}MiB、{len(list(out.iterdir()))} ファイル）")
    print(f"ELAN で開くときの場所: {base}")


if __name__ == "__main__":
    main()
