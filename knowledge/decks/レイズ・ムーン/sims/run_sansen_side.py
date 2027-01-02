"""サイド後の先攻、《大義賊》3枚の相手: 《ニビル》2の枠に何を入れるか。

数えるのは「ノーモアベットを出せて、相手の返しにも残る」割合と、残らなかったときに、
次の自分のターンに《三戦の才》を手札に持っている割合。
《三戦の才》(相手が自分のメインフェイズにモンスターの効果を発動していれば使える) の使い方:
  - 確実にノーモアベットを出せるなら温存し、出した後に相手の手札を見て
    《大義賊》をデッキに戻す。確実な手がなければ2枚ドロー。
  - 《大義賊》がなければ、ほかの突破の札は抜かない (効果を低く見る側)。
相手の動き: 初手5枚に《うらら》があれば最初のドローに、ほかのモンスターの手札誘発が
あれば展開中に使い、条件を満たす。その後、1枚引いて返しのターンに入る。
ほかの前提は run_opp_turn_draws.py と同じ。使い方: python3 run_sansen_side.py [試行回数]
"""

import random
import sys
from collections import Counter

import nomobe_mc_tw as own
import run_2027_matchups as mu
import run_opp_turn_draws as draws

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
BASE = ["うらら"] * 2 + ["G"] + ["ヴェーラー"] * 3 + ["しぐれ"]
PLANS = {  # name: (labels that replace 《ニビル》2, copies of 《三戦の才》)
    "ニビル2のまま": (["ニビル"] * 2, 0),
    "デッキロック2": (["デッキロック"] * 2, 0),
    "三戦1・ニビル1": (["ニビル"], 1),
    "三戦1・デッキロック1": (["デッキロック"], 1),
    "三戦2": ([], 2),
}
# opponent: deck, lines, monster hand traps other than 《うらら》 among the unnamed cards
OPPS = {
    "ウィッチクラフト": (mu.WC_T, mu.lines_wc, 4),
    "光と闇": (mu.LD_S, mu.lines_ld, 7),
    # 《ヴェーラー》3 counts as 《うらら》 (stops a draw), 罠 = 《無限泡影》3・《聖王の粉砕》3
    "アマゾネス": (mu.AMA - Counter(x=9) + Counter(止=3, 罠=6), mu.lines_ama, 4),
}


def play(opp, lines, live, plan, rng):
    extra, k = PLANS[plan]
    labels = BASE + extra
    comp = own.comp(**dict(own.RM, Y=2, X=len(labels), TW=k))
    cards = [t for t, n in enumerate(comp) for _ in range(n)]
    deck = list((opp - Counter(x=live) + Counter(誘発=live)).elements())
    out = Counter()
    for _ in range(N):
        rng.shuffle(deck)
        hand, rest = Counter(deck[:5]), deck[5:]
        first = next((t for t in ("うらら", "止", "罠", "誘発") if hand[t]), None)
        hit = {None: "none", "誘発": "G", "罠": "trap"}.get(first, "urara")
        if first:
            hand[first] -= 1
        if hit == "trap" and hand["誘発"]:
            hit = "urara"  # a monster effect follows, so 《三戦の才》 can be used
        b = draws.Board(labels, rng, hit, cards)
        if not b.ok:
            continue
        out["成立"] += 1
        out["抜ける"] += b.peek
        if b.peek and hand["大義賊"]:
            hand["大義賊"] -= 1
            rest.append("大義賊")
            rng.shuffle(rest)
        lock = bool(b.hand["デッキロック"])
        used = b.opponent_turn()
        traps = Counter({t: b.held[t] for t in ("うらら", "ヴェーラー", "しぐれ")})
        traps["うらら"] = min(1, traps["うらら"])
        traps["戻す"] = used["モンスターを戻す"] + used["ジャックポットで戻す"]
        pile = iter(rest)
        hand[next(pile)] += 1
        found = lines(hand, lambda h, pile=pile: h.update([next(pile)]), lock)
        found = [(n, s | ({"戻す"} if j is True else set()), j) for n, s, j in found]
        robbed = bool(hand["大義賊"])
        kept = mu.stopped(found, traps, b.kira or b.wall)
        out["残る"] += kept
        out["大義賊で失う"] += robbed and not kept
        if robbed and not kept:
            out["次に三戦"] += b.hand["三戦"] > b.peek or b.deck[:1] == ["三戦"]
    return out


if __name__ == "__main__":
    print("相手 / 案\t成立\t出した後に手札を見られる\t成立して残る\t大義賊で失う (次に三戦あり)")
    for name, (opp, lines, live) in OPPS.items():
        for plan in PLANS:
            r = play(opp, lines, live, plan, random.Random(6))
            cells = [f"{r[k] / N:.1%}" for k in ("成立", "抜ける", "残る", "大義賊で失う")]
            cells[-1] += f" ({r['次に三戦'] / max(1, r['大義賊で失う']):.0%})"
            print(f"{name} / {plan}\t" + "\t".join(cells), flush=True)
