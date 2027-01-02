"""先攻1ターン目 (妨害なし) に《ノーモアベット》の素材を場に揃えられる確率。

素材はレベル7のレイズ・ムーン2体。

各局面で成功確率が最大になる行動を選ぶ (期待値の探索)。デッキの並びは知らない前提で、ドローは残りの
デッキから一様に引く。デッキの一番下に戻したカードと、強欲で貪欲な壺で除外したカードは、このターンには
引かないものとして扱う。

指標 A: 自分のターンに2体揃う。
指標 B: A か、ターンの終わりに《レイズ・ムーンの煌めき》を手札に持つ (セットして相手ターンに出す)。
"""

import sys
from functools import cache
from math import comb

# 種類
C, S, K, L, R, Q, T, M, G, Y, F, X, H, P = range(14)
NAMES = [
    "シエロ",
    "シェーナ",
    "クルーシェ",
    "ラピ",
    "キャロル",
    "スクイーズ",
    "星々",
    "街",
    "煌めき",
    "死者蘇生",
    "副葬",
    "その他",
    "七星の宝刀",
    "強欲で貪欲な壺",
]
MON = (C, S, K, L, R)  # 《スクイーズ》に「ドローした時」の効果はない (2027-01-02 訂正)
STAR_TARGETS = (C, S, K, L, R, Q, M, G)  # 星々で一番上に置ける「レイズ・ムーン」カード (星々以外)
NT = 14

# flags
NS, C3, S3, K3, Q2, KIRA2, HUSED, PUSED = (1 << i for i in range(8))

METRIC = "A"


def inc(t, i, d):
    lst = list(t)
    lst[i] += d
    return tuple(lst)


@cache
def V(hand, deck, top, field, cielo, flags, chosen, mf, mu, gyr, gys, gyk):
    if field >= 2:
        return 1.0
    best = 1.0 if (METRIC == "B" and hand[G] > 0) else 0.0
    if best == 1.0:
        return 1.0
    st = (hand, deck, top, field, cielo, flags, chosen, mf, mu, gyr, gys, gyk)

    def upd(**kw):
        d = dict(
            zip(
                (
                    "hand",
                    "deck",
                    "top",
                    "field",
                    "cielo",
                    "flags",
                    "chosen",
                    "mf",
                    "mu",
                    "gyr",
                    "gys",
                    "gyk",
                ),
                st,
                strict=True,
            )
        )
        d.update(kw)
        return (
            d["hand"],
            d["deck"],
            d["top"],
            d["field"],
            d["cielo"],
            d["flags"],
            d["chosen"],
            d["mf"],
            d["mu"],
            d["gyr"],
            d["gys"],
            d["gyk"],
        )

    cands = []
    # 1. キャロルを召喚 -> ③ドロー
    if hand[R] > 0 and not flags & NS:
        s2 = upd(hand=inc(hand, R, -1), field=field + 1, flags=flags | NS)
        cands.append(1.0 if s2[3] >= 2 else draw1(s2))
    # 2. シエロ② (手札か表側の街をデッキの下へ)
    if hand[C] > 0:
        h1 = inc(hand, C, -1)
        for h in cost_choices(h1):
            s2 = upd(hand=inc(h1, h, -1), field=field + 1, cielo=1)
            cands.append(1.0 if s2[3] >= 2 else V(*s2))
        if mf > 0:
            s2 = upd(hand=h1, field=field + 1, cielo=1, mf=mf - 1, mu=max(0, mu - 1))
            cands.append(1.0 if s2[3] >= 2 else V(*s2))
    # 3. シエロ③
    if cielo and not flags & C3:
        cands.append(draw1(upd(flags=flags | C3)))
    # 4-6. 手札から捨てて1枚ドロー
    for t, fl in ((S, S3), (K, K3), (Q, Q2)):
        if hand[t] > 0 and not flags & fl:
            cands.append(draw1(upd(hand=inc(hand, t, -1), gyr=gyr + 1, flags=flags | fl)))
    # 7. 星々① (一番上に置く)
    if hand[T] > 0:
        for t in star_choices(deck, chosen):
            cands.append(
                V(
                    *upd(
                        hand=inc(hand, T, -1),
                        deck=inc(deck, t, -1),
                        top=(t, *top),
                        chosen=chosen | (1 << t),
                        gys=gys + 1,
                    )
                )
            )
    # 8. 星々② (お互い1枚ドロー)
    if gys > 0:
        cands.append(draw1(upd(gys=gys - 1)))
    # 9. 街の発動 (引いた街も、引いた直後に発動して損はないので、ここでは即座に発動扱い)
    if hand[M] > 0:
        return V(*upd(hand=inc(hand, M, -1), mf=mf + 1))
    # 10. 街② (手札を一番上か一番下に戻して1枚ドロー)
    if mf > mu:
        for t in range(NT):
            if hand[t] > 0:
                h1 = inc(hand, t, -1)
                if t in MON:  # 一番上に戻して引き直す -> ①で特殊召喚
                    cands.append(draw1(upd(hand=h1, top=(t, *top), mu=mu + 1)))
                if t in cost_choices(hand):
                    cands.append(draw1(upd(hand=h1, mu=mu + 1)))  # 一番下に戻す
    # 11. おろかな副葬
    if hand[F] > 0:
        if deck[G] > 0:
            cands.append(V(*upd(hand=inc(hand, F, -1), deck=inc(deck, G, -1), gyk=gyk + 1)))
        if deck[T] > 0:
            cands.append(V(*upd(hand=inc(hand, F, -1), deck=inc(deck, T, -1), gys=gys + 1)))
    # 12. 煌めき② (墓地で除外して1枚ドロー)
    if gyk > 0 and not flags & KIRA2:
        cands.append(draw1(upd(gyk=gyk - 1, flags=flags | KIRA2)))
    # 13. 死者蘇生
    if hand[Y] > 0 and gyr > 0:
        s2 = upd(hand=inc(hand, Y, -1), gyr=gyr - 1, field=field + 1)
        cands.append(1.0 if s2[3] >= 2 else V(*s2))
    # 14. 七星の宝刀 (手札のレベル7を除外して2枚ドロー)
    if hand[H] > 0 and not flags & HUSED:
        h1 = inc(hand, H, -1)
        for t in (*MON, Q):
            if h1[t] > 0:
                cands.append(draw2(upd(hand=inc(h1, t, -1), flags=flags | HUSED)))
    # 15. 強欲で貪欲な壺 (一番上が分かっていないときだけ)
    if hand[P] > 0 and not flags & PUSED and not top and sum(deck) >= 12:
        cands.append(draw2(upd(hand=inc(hand, P, -1), flags=flags | PUSED)))
    for c in cands:
        if c > best:
            best = c
            if best >= 1.0:
                break
    return best


def star_choices(deck, chosen):
    ok = [t for t in STAR_TARGETS if deck[t] > 0 and not chosen & (1 << t)]
    pref = [t for t in ok if t in (L, R)]
    out = pref if pref else [t for t in ok if t in MON]
    if METRIC == "B" and G in ok:
        out = [*out, G]
    return tuple(out)


def cost_choices(hand):
    """手札から捨てる・戻すカードの候補。役に立たないカード (その他) があればそれだけにする。"""
    if hand[X] > 0:
        return (X,)
    return tuple(t for t in range(NT) if hand[t] > 0)


def outcomes1(deck, top):
    if top:
        return [(1.0, top[0], deck, top[1:])]
    tot = sum(deck)
    return [(deck[t] / tot, t, inc(deck, t, -1), top) for t in range(NT) if deck[t] > 0]


def after_draw(s, drawn):
    """引いたカード (同時) を手札に加えた状態 s で、①の特殊召喚を選ぶ。"""
    hand, deck, top, field, cielo, flags, chosen, mf, mu, gyr, gys, gyk = s
    pend = [t for t in drawn if t in MON]
    best = V(*s)  # 何も特殊召喚しない
    for mask in range(1, 1 << len(pend)):
        sel = [pend[i] for i in range(len(pend)) if mask >> i & 1]
        h, fld, ci = hand, field, cielo
        for t in sel:
            h = inc(h, t, -1)
            fld += 1
            if t == C:
                ci = 1
        if fld >= 2:
            return 1.0
        s2 = (h, deck, top, fld, ci, flags, chosen, mf, mu, gyr, gys, gyk)
        trig = [t for t in sel if t in (L, R)]
        val = draw1(s2) if trig else V(*s2)  # ラピ②・キャロル③ の1枚ドロー
        best = max(best, val)
    return best


def draw1(s):
    hand, deck, top = s[0], s[1], s[2]
    if not top and sum(deck) == 0:
        return V(*s)
    ev = 0.0
    for p, t, d2, top2 in outcomes1(deck, top):
        ev += p * after_draw((inc(hand, t, 1), d2, top2, *s[3:]), (t,))
    return ev


def draw2(s):
    hand, deck, top = s[0], s[1], s[2]
    ev = 0.0
    for p1, a, d1, t1 in outcomes1(deck, top):
        for p2, b, d2, t2 in outcomes1(d1, t1):
            ev += p1 * p2 * after_draw((inc(inc(hand, a, 1), b, 1), d2, t2, *s[3:]), (a, b))
    return ev


def run(comp, hand_size=5):
    total = sum(comp)
    assert total == 40, total
    denom = comb(total, hand_size)
    res = 0.0
    worst = []

    def rec(i, left, hand):
        nonlocal res
        if i == NT:
            if left:
                return
            w = 1.0
            for t in range(NT):
                w *= comb(comp[t], hand[t])
            w /= denom
            deck = tuple(comp[t] - hand[t] for t in range(NT))
            h0 = list(hand)
            mf0 = h0[M]
            h0[M] = 0
            v = V(tuple(h0), deck, (), 0, 0, 0, 0, mf0, 0, 0, 0, 0)
            res += w * v
            worst.append((w * (1 - v), tuple(hand), v))
            return
        for k in range(min(comp[i], left) + 1):
            hand.append(k)
            rec(i + 1, left - k, hand)
            hand.pop()

    rec(0, hand_size, [])
    worst.sort(reverse=True)
    return res, worst


def comp_of(**kw):
    c = [0] * NT
    for k, v in kw.items():
        c[globals()[k]] = v
    return tuple(c)


# ユーザーのデッキ: その他 = うらら2・G・ドロール・ニビル2・三戦・F&V2・宇宙 = 10
USER = comp_of(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, Y=2, F=1, X=10)
# 捲り札4枚 (F&V2・三戦・宇宙) を 七星の宝刀2・強欲で貪欲な壺2 に替えた場合
DRAW_VARIANT = comp_of(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, Y=2, F=1, X=6, H=2, P=2)

if __name__ == "__main__":
    for metric in ("A", "B"):
        METRIC = metric
        for name, comp in (("ユーザーのデッキ", USER), ("捲り札4枚をドロー札4枚に", DRAW_VARIANT)):
            V.cache_clear()
            p, worst = run(comp)
            print(f"指標{metric} {name}: 成功 {p:.4f} / 失敗 {1 - p:.4f}")
            if name == "ユーザーのデッキ":
                for wf, hand, v in worst[:8]:
                    desc = "、".join(f"{NAMES[t]}{n}" for t, n in enumerate(hand) if n)
                    print(f"    失敗への寄与 {wf:.4f} 成功 {v:.3f}: {desc}")
        sys.stdout.flush()
