"""先攻: 《ノーモアベット》がサーチを「1枚ドロー」に変えることで、相手の返しがどれだけ止まるか。

レイズ・ムーン側の手札誘発・除去は使わず、書き換えだけの効果を取り出す。相手の手札は6枚、
越える手段の数え方は run_2027_matchups.py の lines_* と同じ。1ターン分だけを見る。

- 手段なし: 《ノーモアベット》を越える手段がないまま終わる割合。
- 下限: サーチが書き換えられず、1回でも使えば必ず越える手段を持ってくる、と置いたときの
  「手段なし」(相手に最も都合のよい仮定)。手段なしとの差が、書き換えの効果の上限になる。
- 白紙: 引いた札がすべて役に立たないとしたときの「手段なし」。
- 1枚だけの札: リストに1枚しか入っていない札を引いた割合 (引いて困る札の上限)。
使い方: python3 run_rewritten_draws.py [試行回数]
"""

import random
from collections import Counter

import run_2027_matchups as mu

OPPS = (
    ("アマゾネス", mu.AMA, mu.lines_ama),
    ("ウィッチクラフト", mu.WC, mu.lines_wc),
    ("ウィッチクラフト (大義賊3の形)", mu.WC_T, mu.lines_wc),
    ("光と闇 (リンドウ、大義賊0)", mu.LD_R, mu.lines_ld),
    ("光と闇 (シバタ、大義賊3)", mu.LD_S, mu.lines_ld),
)


def measure(opp, lines, rng):
    single = {c for c, n in opp.items() if n == 1}
    out = Counter()
    for _ in range(mu.N):
        deck = list(opp.elements())
        rng.shuffle(deck)
        rest, got = iter(deck[6:]), []

        def draw(h, rest=rest, got=got):
            got.append(next(rest))
            h.update(got[-1:])

        found = lines(Counter(deck[:6]), draw, False)
        blank = lines(Counter(deck[:6]), lambda h: h.update(["x"]), False)
        out["回数"] += len(got)
        out["0回"] += not got
        out["手段なし"] += not found
        out["下限"] += not found and not got
        out["白紙"] += not blank
        out["1枚だけ"] += any(c in single for c in got)
    drew = mu.N - out["0回"]
    return {k: v / (drew if k == "1枚だけ" else mu.N) for k, v in out.items()}


if __name__ == "__main__":
    print("相手\t書き換え/ターン\t0回\t手段なし\t下限\t白紙\t1枚だけの札\t手札誘発など")
    for name, opp, lines in OPPS:
        r = measure(opp, lines, random.Random(7))
        dead = (opp["x"] + opp["うらら"]) / sum(opp.values())
        rates = "\t".join(f"{r[k]:.0%}" for k in ("0回", "手段なし", "下限", "白紙", "1枚だけ"))
        print(f"{name}\t{r['回数']:.2f}\t{rates}\t{dead:.0%}", flush=True)
