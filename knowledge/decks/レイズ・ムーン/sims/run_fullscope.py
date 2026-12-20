"""手札誘発・捲り札・《三戦の才》も抜く候補に入れて、ノーモアベットを作れない確率と、ノーモアベットと《煌めき》がそろう確率を比べる。
計算では、手札誘発・捲り札・《三戦の才》はどれもコンボに関わらないカード (X) として同じに扱う。"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nomobe_mc_c import run, NT, W
from nomobe_prob import C, S, K, L, R, Q, T, M, G, Y, F, X, H, P
base = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, F=1, Y=2, X=10)
def make(cut=(), add=()):
    d = dict(base)
    for k in cut: d[k] -= 1
    for k in add: d[k] = d.get(k, 0) + 1
    c = [0] * NT
    for k, v in d.items():
        c[W if k == "W" else globals()[k]] = v
    return tuple(c), sum(d.values())
n = int(sys.argv[1])
V = [
    ("今のレシピ", (), ()),
    ("X1→貪欲", ("X",), ("P",)),
    ("X1・マジック蘇生→貪欲2", ("X", "Y"), ("P", "P")),
    ("X1・マジック蘇生→貪欲・チキン", ("X", "Y"), ("P", "W")),
    ("X2→貪欲2", ("X", "X"), ("P", "P")),
]
for name, cut, add in V:
    comp, size = make(cut, add)
    a = 1 - run(comp, "A", n); c = run(comp, "C", n)
    print(f"{name}\t{size}枚\tA失敗 {a:.4f}\tC成功 {c:.4f}", flush=True)
