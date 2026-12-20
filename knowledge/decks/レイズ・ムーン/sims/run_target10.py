"""手札誘発・捲り札・《三戦の才》・《煌めき》を残したまま、ノーモアベットを作れない確率を10%以下にできる組み合わせを探す。"""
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
    ("マジック蘇生→貪欲 (40)", (), ("Y",), ("P",)),
    ("マジック蘇生→貪欲、+チキン (41)", (), ("Y",), ("P", "W")),
    ("マジック蘇生→貪欲、+七星 (41)", (), ("Y",), ("P", "H")),
    ("マジック蘇生→貪欲、+貪欲 (41)", (), ("Y",), ("P", "P")),
    ("マジック蘇生・ラピ→貪欲・チキン (40)", (), ("Y", "L"), ("P", "W")),
    ("マジック蘇生・ラピ→貪欲・七星 (40)", (), ("Y", "L"), ("P", "H")),
    ("マジック蘇生・ラピ→貪欲2 (40)", (), ("Y", "L"), ("P", "P")),
    ("蘇生2→貪欲・チキン (40)", (), ("Y", "Y"), ("P", "W")),
    ("蘇生2→貪欲2 (40)", (), ("Y", "Y"), ("P", "P")),
    ("+貪欲・チキン (42)", (), (), ("P", "W")),
]
for name, _, cut, add in V:
    comp, size = make(cut, add)
    a = 1 - run(comp, "A", n); c = run(comp, "C", n)
    print(f"{name}\t{size}枚\tA失敗 {a:.4f}\tC成功 {c:.4f}", flush=True)
