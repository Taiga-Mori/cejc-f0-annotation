"""計算機の空き具合を見ながら、処理を 1 件ずつ投入する。

python dispatch.py --items <リスト> --cmd "... {} ..." --done "<出力のパス>/{}.csv" [選択肢]

- CPU の使用率（/proc/stat）と空きメモリ（/proc/meminfo）を見て、投入してよい数を決める。
- 混んできたら新しく投入しないだけで、走っているものは止めない（途中終了させない）。
- 投入は 1 件ずつ。投入のあとは --settle 秒おいて、使用率に表れるのを待つ。
- --done のパスがすでにあるものは投入しない（途中から再開できる）。
- --claim を付けると、作業ごとに小さなロックを作ってから始める。複数の計算機で同じリストを
  共有しても取り合いにならず、空いている計算機が多くを引き受ける。
- --wait-flag を付けると、未処理が残っている間は待って繰り返す（前の段の出力を追いかけるとき）。
  そのフラグのファイルができていて、かつ進みが止まったら終わる。
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--items", required=True, help="1 行 1 件の作業リスト")
p.add_argument("--cmd", required=True, help="実行するコマンド。{} を作業の名前に置き換える")
p.add_argument("--done", required=True, help="できあがりのパス。{} を置き換えたものがあれば済みとみなす")
p.add_argument("--max", type=int, default=16, help="この計算機で同時に走らせる上限")
p.add_argument("--min", type=int, default=1, help="混んでいても最低これだけは走らせる")
p.add_argument("--cores-per-job", type=float, default=1.0, help="1 件が使うコア数の目安")
p.add_argument("--mem-per-job", type=float, default=0.5, help="1 件が使うメモリの目安（GiB）")
p.add_argument("--util", type=float, default=0.85, help="計算機全体の使用率をこの割合までに抑える")
p.add_argument("--mem-reserve", type=float, default=8.0, help="空けておくメモリ（GiB）")
p.add_argument("--settle", type=float, default=20.0, help="1 件投入したあと待つ秒数")
p.add_argument("--idle", type=float, default=30.0, help="投入できないときに待つ秒数")
p.add_argument("--wait-flag", default="", help="前の段の完了フラグ。未処理を待つときに指定する")
p.add_argument("--claim", default="", help="ロックを置くフォルダ（複数の計算機で分け合うとき）")
p.add_argument("--claim-stale", type=float, default=10800.0, help="この秒数より古いロックは引き取る")
p.add_argument("--log-every", type=float, default=300.0, help="状況を書き出す間隔（秒）")
a = p.parse_args()

CORES = os.cpu_count()
items = [x.strip() for x in open(a.items) if x.strip()]
if a.claim:
    Path(a.claim).mkdir(parents=True, exist_ok=True)


def claim(item):
    """その作業を自分が引き受けてよいか。ロックを作れたら引き受ける。"""
    if not a.claim:
        return True
    q = Path(a.claim) / f"{item}.lock"
    mark = f"{os.uname().nodename} {os.getpid()} {time.time():.0f}\n".encode()
    try:
        fd = os.open(q, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, mark)
        os.close(fd)
        return True
    except FileExistsError:
        try:
            if time.time() - q.stat().st_mtime > a.claim_stale:   # 落ちた計算機のぶんを引き取る
                q.write_bytes(mark)
                print(f"DISPATCH_TAKEOVER {item}", flush=True)
                return True
        except OSError:
            pass
        return False


def unclaim(item):
    """できあがっていなければロックを外して、ほかの計算機に渡す。"""
    if a.claim and not Path(a.done.replace("{}", item)).exists():
        Path(a.claim, f"{item}.lock").unlink(missing_ok=True)


def cpu_busy(prev, interval=3.0):
    """全体の CPU 使用率（0〜1）。/proc/stat の差分で測る。"""
    def snap():
        f = list(map(int, open("/proc/stat").readline().split()[1:]))
        return sum(f), f[3] + f[4]      # 全体, idle + iowait
    if prev is None:
        prev = snap()
        time.sleep(interval)
    now = snap()
    dt, di = now[0] - prev[0], now[1] - prev[1]
    return (1 - di / dt if dt > 0 else 0.0), now


def mem_available():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 2**20   # GiB
    return 0.0


running, queue, prev = {}, list(items), None
fails = {}                                   # 作業ごとの失敗の数
last_log, stalled = 0.0, 0
print(f"DISPATCH_START {os.uname().nodename} コア {CORES} 作業 {len(items)} 件 上限 {a.max}", flush=True)
while True:
    for item, proc in list(running.items()):            # 終わったものを回収する（止めはしない）
        if proc.poll() is not None:
            del running[item]
            unclaim(item)
            if proc.returncode != 0:
                fails[item] = fails.get(item, 0) + 1
                print(f"DISPATCH_FAIL {item} 終了コード {proc.returncode}（{fails[item]} 回目）", flush=True)
                if fails[item] >= 3 and item in items:
                    items.remove(item)       # 3 回だめなら飛ばす（原因を直してから流し直す）
                    print(f"DISPATCH_SKIP {item} を飛ばす", flush=True)

    queue = [i for i in items if not Path(a.done.replace("{}", i)).exists() and i not in running]
    if not queue and not running:
        if not a.wait_flag:
            break
        left = [i for i in items if not Path(a.done.replace("{}", i)).exists()]
        if not left:
            break
        if Path(a.wait_flag).exists():                  # 前の段は終わったのに進まない＝これ以上は進めない
            stalled += 1
            if stalled >= 3:
                print(f"DISPATCH_GIVEUP 残り {len(left)} 件（前の段が終わっても進まなかった）", flush=True)
                break
        queue = left
        time.sleep(a.idle)
        continue

    busy, prev = cpu_busy(prev)
    mine = sum(1 for _ in running) * a.cores_per_job
    others = max(0.0, busy * CORES - mine)              # 他の人が使っているぶん
    room_cpu = int((CORES * a.util - others) / a.cores_per_job)
    room_mem = int((mem_available() - a.mem_reserve) / a.mem_per_job)
    target = max(a.min, min(a.max, room_cpu, room_mem + len(running)))

    if time.time() - last_log > a.log_every:
        print(f"DISPATCH_STATE 走っている {len(running)} 件 → 目標 {target} 件 / 残り {len(queue)} 件 "
              f"（使用率 {busy * 100:.0f}% 他の人 {others:.1f} コア 空きメモリ {mem_available():.0f}GiB）", flush=True)
        last_log = time.time()

    if queue and len(running) < target:
        item = next((i for i in queue if claim(i)), None)   # ロックを取れたものを 1 つ
        if item is None:
            time.sleep(a.idle)       # ほかの計算機が残りを処理している
            continue
        queue.remove(item)
        running[item] = subprocess.Popen(a.cmd.replace("{}", item), shell=True)
        print(f"DISPATCH_RUN {item} （{len(running)} 件目、残り {len(queue)} 件）", flush=True)
        time.sleep(a.settle)
    else:
        time.sleep(a.idle if not queue else min(a.idle, 10.0))

for proc in running.values():                            # 走っているものは最後まで待つ
    proc.wait()
print(f"DISPATCH_DONE {os.uname().nodename} 済 {sum(1 for i in items if Path(a.done.replace('{}', i)).exists())}/{len(items)}", flush=True)
