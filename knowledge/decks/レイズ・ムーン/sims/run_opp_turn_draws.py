"""先攻: 相手ターンに引いたレイズ・ムーンで、どれだけ妨害が増えるかのモデル (2027-01-02)。

ユーザーの指摘「手札がほぼすべて手札誘発になるので、見かけより妨害が多い」を測る。
原文では、手札に持っているレイズ・ムーンは相手ターンに出せない (《スクイーズ》だけが使える)。
相手ターンに働くのは、効果で「引いた」レイズ・ムーン (①で特殊召喚)。

1. 自分の1ターン目: nomobe_mc_tw.simulate で2体を並べ、ノーモアベットを出す。
   手札誘発はなるべくコストにせず、引ける札を使い切り、《スクイーズ》1枚と《星々》1枚は相手ターンのために残す
   (《星々》①で、引かせる札を一番上に置く)。
2. 相手ターン: 次のドローを1つずつ使う。ノーモアベット①、場の《シエロ》③、手札の《スクイーズ》①、
   墓地の《煌めき》②。引いた札は、
   シェーナ = モンスター1体を戻す、クルーシェ = 魔法・罠1枚を戻す、ラピ・キャロル = もう1枚引く、
   シエロ = ③で引く (1ターンに1度)、手札誘発 = 1枚。
   ラピがほかの1体と並べば、③で《ジャックポット》をX召喚し、②で素材の数だけ戻す (1ターンに1度)。
数えないもの: 《増殖するG》のドロー、ノーモアベットのサーチの書き換え、《眠らない街》①、
相手が自分の《うらら》《剣聖》③などでこちらを止めること (高く出る側)。
後半は、この妨害を入れて run_2027_matchups.py の「返しに残る確率」を測り直す。
使い方: python3 run_opp_turn_draws.py [試行回数]
"""

import random
import sys
from collections import Counter

import nomobe_mc_tw as own
import run_2027_matchups as mu
from nomobe_prob import C, F, G, K, L, M, P, Q, R, S, T, X, Y

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
BODY = (C, S, K, L, R)
NAME = {C: "C", S: "S", K: "K", L: "L", R: "R", Q: "Q", T: "T", M: "M", G: "煌めき", Y: "Y", F: "F"}
NAME[P] = "P"
NAME[own.TW] = (
    "三戦"  # 《三戦の才》 draws like the 瞬き of nomobe_mc_tw: only after a monster effect
)
TRAPS = {
    "1戦目": ["うらら"] * 2 + ["G"] + ["ヴェーラー"] * 3 + ["ニビル"] * 2 + ["しぐれ"],
    "サイド後": ["うらら"] * 2 + ["G"] + ["ヴェーラー"] * 3 + ["デッキロック"] * 2 + ["しぐれ"],
}
CARDS = [t for t, k in enumerate(own.comp(**dict(own.RM, Y=2, X=9))) for _ in range(k)]


class Board:
    def __init__(self, labels, rng, hit, cards=CARDS):
        st, hand, deck = own.simulate(cards, hit, rng, full=True)
        self.ok = st["field"] >= 2
        if not self.ok:
            return
        labels = labels[:]
        rng.shuffle(labels)
        self.hand = Counter({NAME[t]: n for t, n in enumerate(hand) if n and t != X})
        for _ in range(hand[X]):
            self.hand[labels.pop()] += 1
        self.deck = [NAME[t] if t != X else labels.pop() for t in deck]
        self.st, self.field = st, []
        self.c3 = st["c3"]
        types = st["types"]
        if types[-1] in (L, R):
            self.draw()
        if C in types and not self.c3:
            self.c3 = True
            self.draw()
        self.finish()

    def draw(self):
        if self.st["urara"]:  # the first draw effect is stopped by 《うらら》
            self.st["urara"] = False
            return
        if not self.deck:
            return
        t = self.deck.pop(0)
        if t in "CSKLR" and len(self.field) < 5:
            self.enter(t)
        else:
            self.hand[t] += 1

    def enter(self, t):
        self.field.append(t)
        if t in "LR":
            self.draw()
        if t == "C" and not self.c3:
            self.c3 = True
            self.draw()

    def stack(self, order):
        """《星々》①: a chosen card goes on top of the deck."""
        pick = next((t for t in order if t in self.deck), None)
        if pick:
            self.hand["T"] -= 1
            self.deck.remove(pick)
            self.deck.insert(0, pick)
        return pick

    def finish(self):
        h, st = self.hand, self.st
        towns, ns, pot = st["mf"] - st["mu"], st["ns"], st["p_used"]
        s3, k3, q2 = st["s3"], st["k3"], st["q2"]
        bet, self.gy_kira = True, st["gyk"]
        while True:
            if h["M"]:
                h["M"] -= 1
                towns += 1
            elif towns > 0:
                towns -= 1
                # a ラピ (or a spare キャロル) in hand goes on top and is drawn again: ① summons it
                t = "L" if h["L"] else "R" if h["R"] and ns else None
                if t and len(self.field) < 5:
                    h[t] -= 1
                    self.deck.insert(0, t)
                self.draw()
            elif bet:
                bet = False
                self.draw()
            elif h["R"] and not ns and len(self.field) < 5:
                h["R"] -= 1
                ns = True
                self.enter("R")
            elif h["P"] and not pot and len(self.deck) >= 12:
                h["P"] -= 1
                pot = True
                del self.deck[:10]
                self.draw()
                self.draw()
            elif h["T"] >= 2 and self.stack("LSR"):
                self.draw()  # 《星々》② draws the chosen card
            elif h["S"] and not s3:
                h["S"] -= 1
                s3 = True
                self.draw()
            elif h["K"] and not k3:
                h["K"] -= 1
                k3 = True
                self.draw()
            elif h["Q"] >= 2 and not q2:
                h["Q"] -= 1
                q2 = True
                self.draw()
            elif h["C"] and "C" not in self.field and self.cost():
                h["C"] -= 1
                self.enter("C")
            else:
                break
        if h["F"] and "煌めき" in self.deck:
            self.deck.remove("煌めき")
            self.gy_kira += 1
        self.peek = bool(h["三戦"]) and st["live"] and not st["tw_used"]
        self.jack = 0
        if len(self.field) >= 2 and "L" not in self.field:  # no ラピ③ later: overlay now
            keep = ["C"] if "C" in self.field and len(self.field) >= 3 else []
            self.jack = len(self.field) - len(keep)
            self.field = keep
        if h["T"]:
            self.stack("LS" if self.field or self.jack else "SL")

    def cost(self):
        for t in ("S", "K", "L", "R", "P", "Y"):
            if self.hand[t]:
                self.hand[t] -= 1
                return True
        return False

    def opponent_turn(self):
        """Returns what the draws in the opponent's turn add."""
        h = self.hand
        out = Counter()
        self.held = Counter({t: h[t] for t in ("うらら", "ヴェーラー", "ニビル", "しぐれ")})
        self.kira, self.wall = h["煌めき"] > 0, self.jack > 0
        jack, used, c3 = max(self.jack, int(self.kira)), False, False  # ② is once per turn
        todo = 1 + bool(h["Q"]) + bool(self.gy_kira)
        if "C" in self.field:
            c3 = True
            todo += 1
        while todo and self.deck:
            todo -= 1
            out["引いた"] += 1
            t = self.deck.pop(0)
            if t not in "CSKLR" or len(self.field) >= 5:
                if t in ("うらら", "ヴェーラー", "ニビル", "しぐれ"):
                    out["手札誘発"] += 1
                    self.held[t] += 1
                continue
            self.field.append(t)
            out["モンスターを戻す"] += t == "S"
            out["魔法・罠を戻す"] += t == "K"
            todo += t in "LR"
            if t == "C" and not c3:
                c3 = True
                todo += 1
            if jack and not used:
                used = True
                out["ジャックポットで戻す"] += jack
        if "L" in self.field and len(self.field) >= 2:
            self.wall = True
            if not used:
                out["ジャックポットで戻す"] += len(self.field)
        return out


def boards(kind, rng, n, hit="none"):
    while n:
        b = Board(TRAPS[kind], rng, hit)
        if b.ok:
            n -= 1
            yield b


LEFT = {"煌めき": "煌めき", "Y": "死者蘇生", "L": "ラピ", "Q": "スクイーズ"}
LEFT |= dict.fromkeys("CSKRFPMT", "ほか")


def groups(hand):
    """Fold the hand into the groups of LEFT; every other card is a hand trap."""
    out = Counter()
    for t, n in hand.items():
        out[LEFT.get(t, "手札誘発")] += n
    return out


def count(kind, hit):
    rng, tot, hits, held, full = random.Random(3), Counter(), Counter(), 0, Counter()
    left, traps, has_g = Counter(), Counter(), 0
    for b in boards(kind, rng, N, hit):
        inhand = (
            min(1, b.hand["うらら"]) + b.hand["ヴェーラー"] + b.hand["しぐれ"] + b.hand["ニビル"]
        )
        g = groups(b.hand)
        left.update(g)
        has_g += b.hand["G"] > 0
        traps[min(4, g["手札誘発"])] += 1
        out = b.opponent_turn()
        tot.update(out)
        bounce = out["モンスターを戻す"] + out["魔法・罠を戻す"] + out["ジャックポットで戻す"]
        held += inhand
        hits[min(3, bounce)] += 1
        full[min(4, bounce + out["手札誘発"] + inhand)] += 1
    print("ターンの終わりの手札 " + " ".join(f"{k} {n / N:.2f}" for k, n in left.most_common()))
    print("  うち手札誘発の枚数: " + " ".join(f"{k}={traps[k] / N:.0%}" for k in sorted(traps)))
    print(f"  うち《増殖するG》がある割合: {has_g / N:.0%}")
    print(f"相手ターンに引く枚数 {tot['引いた'] / N:.2f}")
    for k in ("モンスターを戻す", "魔法・罠を戻す", "ジャックポットで戻す", "手札誘発"):
        print(f"  {k} {tot[k] / N:.2f}")
    print(f"自分のターンの終わりに手札にある手札誘発 {held / N:.2f}")
    for name, c in (("戻す数", hits), ("戻す数＋手札誘発", full)):
        top = max(c)
        print(
            f"{name}: "
            + " ".join(f"{k}{'+' if k == top else ''}={c[k] / N:.0%}" for k in sorted(c))
        )


def survive(kind, opp, lines, with_draws, hit="none"):
    rng, held = random.Random(4), 0
    for b in boards(kind, rng, N, hit):
        lock = bool(b.hand["デッキロック"])
        traps = Counter({t: b.hand[t] for t in ("うらら", "ヴェーラー", "しぐれ")})
        jackpot = bool(b.hand["煌めき"])
        if with_draws:
            out = b.opponent_turn()
            traps = Counter({t: b.held[t] for t in ("うらら", "ヴェーラー", "しぐれ")})
            traps["戻す"] = out["モンスターを戻す"] + out["ジャックポットで戻す"]
            jackpot = b.kira or b.wall
        traps["うらら"] = min(1, traps["うらら"])
        deck = list(opp.elements())
        rng.shuffle(deck)
        rest = iter(deck[6:])
        found = lines(Counter(deck[:6]), lambda h, rest=rest: h.update([next(rest)]), lock)
        # 《シェーナ》② and 《ジャックポット》② cannot answer 《大義賊》 or 《超魔剣士》
        found = [(k, s | ({"戻す"} if j is True else set()), j) for k, s, j in found]
        held += mu.stopped(found, traps, jackpot)
    return held / N


def second(kind, opp):
    """後攻1戦目: G・《スクイーズ》①で3枚引いたとき、引いたレイズ・ムーンも数えるか。

    《シェーナ》で1体戻す、《ラピ》ともう1体で相手ターンにX召喚する、のそれぞれで、
    相手の結果が1段 (最大→途中→止まる) 下がると置く (仮定)。手札誘発だけを数えた値と並べる。
    """
    rng, old, new = random.Random(5), Counter(), Counter()
    for _ in range(N):
        labels = TRAPS["1戦目"][:]
        rng.shuffle(labels)
        cards = [NAME[t] if t != X else labels.pop() for t in rng.sample(CARDS, len(CARDS))]
        me, h = Counter(cards[:5]), mu.sample(opp, 5, rng)
        a = b = mu.turn1(kind, h, me)
        if a and (me["G"] or me["Q"]) and not h["うらら"]:
            a = mu.turn1(kind, h, Counter(cards[:8]))
            todo, field, got, rest = 3, [], Counter(), cards[5:]
            while todo:
                todo -= 1
                t = rest.pop(0)
                if t in "CSKLR":
                    field.append(t)
                    todo += t in "LR" or (t == "C" and field.count("C") == 1)
                else:
                    got[t] += 1
            b = mu.turn1(kind, h, me + got)
            b = max(0, b - ("S" in field) - ("L" in field and len(field) >= 2))
        old[a] += 1
        new[b] += 1
    return [" / ".join(f"{c[k] / N:.0%}" for k in (0, 1, 2)) for c in (old, new)]


if __name__ == "__main__":
    for hit, label in (("none", "妨害を受けない"), ("urara", "最初のドローに《うらら》を受けた")):
        print(f"== 先攻 ({label}、ノーモアベットを出せた場合)")
        count("1戦目", hit)
    opps = (
        ("アマゾネス", mu.AMA, mu.lines_ama, "ama"),
        ("ウィッチクラフト (大義賊0)", mu.WC, mu.lines_wc, "wc"),
        ("ウィッチクラフト (大義賊3)", mu.WC_T, mu.lines_wc, "wc"),
        ("光と闇 (大義賊0)", mu.LD_R, mu.lines_ld, "ld"),
        ("光と闇 (大義賊3)", mu.LD_S, mu.lines_ld, "ld"),
    )
    print("== ノーモアベットが返しに残る: 引いた分を数えない → 数える (うららを受けた後)")
    for kind in TRAPS:
        for name, opp, lines, _ in opps:
            a, b = (survive(kind, opp, lines, w) for w in (False, True))
            c = survive(kind, opp, lines, True, "urara")
            print(f"  {kind} {name}\t{a:.0%} → {b:.0%} ({c:.0%})", flush=True)
    print("== 後攻1戦目 (止まる / 途中 / 最大): 手札誘発だけ → 引いたレイズ・ムーンも")
    for name, opp, _, kind in opps:
        print(f"  {name}\t" + " → ".join(second(kind, opp)), flush=True)
