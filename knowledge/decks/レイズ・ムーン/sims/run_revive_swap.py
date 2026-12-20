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
base = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, F=1)
V = [
    ("元のレシピ", comp(**base, Y=2, X=10)),
    ("蘇生1→手札誘発", comp(**base, Y=1, X=11)),
    ("蘇生1→強欲で貪欲な壺", comp(**base, Y=1, X=10, P=1)),
    ("蘇生1→チキンレース", comp(**base, Y=1, X=10, W=1)),
    ("蘇生2→強貪1・チキンレース1", comp(**base, Y=0, X=10, P=1, W=1)),
]
for metric in ("A", "B"):
    for name, c in V:
        p = run(c, metric, n)
        print(f"指標{metric} {name}: 失敗 {1-p:.4f} (±{1.96*(p*(1-p)/n)**0.5:.4f})", flush=True)
