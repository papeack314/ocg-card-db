"""2026-12-24: 《ドロール》の禁止 (2027-01-01) で空くメインの1枠と、
サイドの神罠3枠の比較 (後攻のアマゾネス戦)。

モデルと仮定は run_amazoness_g_squeeze.py (レポート6.18)、
《無限泡影》の扱いは run_amazoness_houyou.py (6.21) と同じ。
神の警告・神の通告は罠なので、後攻の相手の1ターン目には数えない。
使い方: python3 run_2027_slots.py [試行回数]
"""

import random
import sys

# 試行回数を先に読む (run_amazoness_houyou は import 時に sys.argv を書き換える)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 200000
from run_amazoness_houyou import D1, RM, evaluate  # noqa: E402

MAIN = {**RM, "うらら": 2, "G": 1, "ヴェーラー": 3}  # ドロールの枠を除いた、モデルが数える札
g1 = {
    "今 (ドロール1)": {**MAIN, "ドロール": 1},
    "ドロール→数えない札": {**MAIN},
    "ドロール→泡影1": {**MAIN, "泡影": 1},
    "ドロール→わらし1": {**MAIN, "わらし": 1},
}
SIDE = {**MAIN, "わらし": 3}
g2 = {
    "今の表 (ドロール1・わらし3・宇宙2)": {**SIDE, "ドロール": 1, "宇宙": 2},
    "1月・泡影0 (わらし3・宇宙2)": {**SIDE, "宇宙": 2},
    "1月・泡影1 (わらし3・宇宙2)": {**SIDE, "宇宙": 2, "泡影": 1},
    "1月・泡影2 (わらし3・宇宙2)": {**SIDE, "宇宙": 2, "泡影": 2},
    "1月・泡影3 (わらし3・宇宙2)": {**SIDE, "宇宙": 2, "泡影": 3},
    "1月・泡影3 (わらし3・宇宙1)": {**SIDE, "宇宙": 1, "泡影": 3},
    "1月・泡影3 (わらし3・宇宙0)": {**SIDE, "泡影": 3},
}
if __name__ == "__main__":
    for title, builds in (("1戦目", g1), ("サイド後", g2)):
        print("==", title, "(別の初動 50% / 65% / 80%)")
        for name, d in builds.items():
            r = []
            for backup in (0.5, 0.65, 0.8):
                random.seed(1)
                r.append(evaluate(D1, d, backup, N=N))
            print(f"{name}: " + " / ".join(f"{x:.1%}" for x in r))
