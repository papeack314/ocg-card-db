import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nomobe_mc_cr import run, NT, W
from nomobe_prob import C, S, K, L, R, Q, T, M, G, Y, F, X, H, P
def comp(**kw):
    c = [0] * NT
    for k, v in kw.items():
        c[globals()[k]] = v
    return tuple(c)
n = int(sys.argv[1])
base = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, F=1, Y=2)
V = [
    ("元のレシピ", comp(**base, X=10)),
    ("1枚→貪欲", comp(**base, X=9, P=1)),
    ("2枚→貪欲・七星", comp(**base, X=8, P=1, H=1)),
    ("2枚→貪欲・チキン", comp(**base, X=8, P=1, W=1)),
    ("2枚→貪欲2", comp(**base, X=8, P=2)),
    ("3枚→貪欲・七星2", comp(**base, X=7, P=1, H=2)),
]
for metric in ("A", "B"):
    for name, c in V:
        p = run(c, metric, n)
        print(f"指標{metric} {name}: 失敗 {1-p:.4f} (±{1.96*(p*(1-p)/n)**0.5:.4f})", flush=True)
