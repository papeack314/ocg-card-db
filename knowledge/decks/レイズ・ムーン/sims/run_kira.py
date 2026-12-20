"""ノーモアベットと《煌めき》の両方を持てる確率 (指標 C) を、候補ごとに比べる。"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nomobe_mc_c import run, NT
from nomobe_prob import C, S, K, L, R, Q, T, M, G, Y, F, X, H, P, NAMES
base = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, F=1, Y=2, X=10)
def comp(d):
    c = [0] * NT
    for k, v in d.items():
        c[globals()[k]] = v
    return tuple(c)
n = int(sys.argv[1])
V = [("今のレシピ", dict(base))]
for k in ["X", "Y", "G", "L"]:
    d = dict(base); d[k] -= 1; d["P"] = 1
    V.append((f"{NAMES[globals()[k]]}1→貪欲", d))
d = dict(base); d["P"] = 1
V.append(("41枚 (貪欲を足す)", d))
for name, d in V:
    a = 1 - run(comp(d), "A", n); c = run(comp(d), "C", n)
    print(f"{name}\tA失敗 {a:.4f}\tC成功 {c:.4f}", flush=True)
