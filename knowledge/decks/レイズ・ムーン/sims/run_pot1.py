import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nomobe_prob import comp_of, USER
from nomobe_mc import run
n = int(sys.argv[1])
POT1 = comp_of(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, Y=2, F=1, X=9, P=1)
for metric in ("A", "B"):
    for name, comp in (("ユーザーのデッキ", USER), ("宇宙→貪欲1", POT1)):
        p = run(comp, metric, n)
        print(f"指標{metric} {name}: 失敗 {1-p:.4f} (±{1.96*(p*(1-p)/n)**0.5:.4f})", flush=True)
