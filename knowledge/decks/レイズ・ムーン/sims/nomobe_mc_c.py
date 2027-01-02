"""nomobe_mc_cr.py に指標 C を加えたもの。

指標 C: 自分のターンにレベル7のレイズ・ムーン2体を並べ (ノーモアベット)、
さらにターンの終わりに《煌めき》を手札に持つ。2体を並べた後は、《煌めき》を引くために次の手を使う。
- ランダムなドロー: 《シエロ》③、
  《眠らない街》② (魔法使い族のレイズ・ムーンXモンスターがいるので1枚ドロー)、
  《ノーモアベット》のX素材を取り除いて1枚ドロー、墓地の《星々》②・《煌めき》②、
  《強欲で貪欲な壺》、《チキンレース》
- 確実な手: 手札の《星々》①で《煌めき》をデッキの一番上に置き、②で引く
指標 C では、確実な手で2体を並べる手順を、手札の《煌めき》をなるべくコストにしない順で
1手ずつ実行する。

先攻1ターン目 (妨害なし) にレベル7のレイズ・ムーン2体を場に揃えられる確率を、
優先順位で動く手順で試す。

種類と効果の扱いは nomobe_prob.py と同じ。
ドローで引いたレイズ・ムーンのモンスターは、常に①で特殊召喚する。
"""

import random
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from nomobe_prob import MON, C, F, G, H, K, L, M, P, Q, R, S, T, X, Y

W = 14  # チキンレース
NT = 15


def det_reachable(hand, field, ns, gyr, mf, mu, chosen, deck_set, s3, k3, q2, depth=0):
    """ランダムなドローに頼らず (確実な手段だけで) レベル7を2体並べられるか。"""
    if field >= 2:
        return True
    if depth > 6:
        return False
    h = hand

    def rec(h2, **kw):
        a = dict(field=field, ns=ns, gyr=gyr, mf=mf, mu=mu, chosen=chosen, s3=s3, k3=k3, q2=q2)
        a.update(kw)
        return det_reachable(
            h2,
            a["field"],
            a["ns"],
            a["gyr"],
            a["mf"],
            a["mu"],
            a["chosen"],
            deck_set,
            a["s3"],
            a["k3"],
            a["q2"],
            depth + 1,
        )

    def dec(t, n=1):
        h2 = list(h)
        h2[t] -= n
        return h2

    if h[R] > 0 and not ns and rec(dec(R), field=field + 1, ns=True):
        return True
    if h[C] > 0:
        h1 = dec(C)
        for c in range(NT):
            if h1[c] > 0:
                h2 = list(h1)
                h2[c] -= 1
                if rec(h2, field=field + 1):
                    return True
        if mf > 0 and rec(h1, field=field + 1, mf=mf - 1, mu=max(0, mu - 1)):
            return True
    if h[T] > 0:
        for t in MON:
            if t in deck_set and t not in chosen:
                if rec(dec(T), field=field + 1, chosen=chosen | {t}):
                    return True
                break
    if mf > mu:
        for t in MON:
            if h[t] > 0 and rec(dec(t), field=field + 1, mu=mu + 1):
                return True
    if h[Y] > 0 and gyr > 0 and rec(dec(Y), field=field + 1, gyr=gyr - 1):
        return True
    for t, used, key in ((S, s3, "s3"), (K, k3, "k3"), (Q, q2, "q2")):
        if h[t] > 0 and not used and h[Y] > 0 and rec(dec(t), gyr=gyr + 1, **{key: True}):
            return True
    return False


def det_path(hand, field, ns, gyr, mf, mu, chosen, deck_set, s3, k3, q2, cost_order, depth=0):
    """det_reachable と同じ探索で、届く手順 (手のリスト) を返す。届かなければ None。"""
    if field >= 2:
        return []
    if depth > 6:
        return None
    h = hand

    def rec(h2, **kw):
        a = dict(field=field, ns=ns, gyr=gyr, mf=mf, mu=mu, chosen=chosen, s3=s3, k3=k3, q2=q2)
        a.update(kw)
        return det_path(
            h2,
            a["field"],
            a["ns"],
            a["gyr"],
            a["mf"],
            a["mu"],
            a["chosen"],
            deck_set,
            a["s3"],
            a["k3"],
            a["q2"],
            cost_order,
            depth + 1,
        )

    def dec(t, n=1):
        h2 = list(h)
        h2[t] -= n
        return h2

    if h[R] > 0 and not ns:
        r = rec(dec(R), field=field + 1, ns=True)
        if r is not None:
            return [("ns",), *r]
    if h[C] > 0:
        h1 = dec(C)
        for c in cost_order:
            if h1[c] > 0:
                h2 = list(h1)
                h2[c] -= 1
                r = rec(h2, field=field + 1)
                if r is not None:
                    return [("cielo", c), *r]
        if mf > 0:
            r = rec(h1, field=field + 1, mf=mf - 1, mu=max(0, mu - 1))
            if r is not None:
                return [("cielo", "town"), *r]
    if h[T] > 0:
        for t in MON:
            if t in deck_set and t not in chosen:
                r = rec(dec(T), field=field + 1, chosen=chosen | {t})
                if r is not None:
                    return [("star", t), *r]
                break
    if mf > mu:
        for t in MON:
            if h[t] > 0:
                r = rec(dec(t), field=field + 1, mu=mu + 1)
                if r is not None:
                    return [("town", t), *r]
    if h[Y] > 0 and gyr > 0:
        r = rec(dec(Y), field=field + 1, gyr=gyr - 1)
        if r is not None:
            return [("revive",), *r]
    for t, used, key in ((S, s3, "s3"), (K, k3, "k3"), (Q, q2, "q2")):
        if h[t] > 0 and not used and h[Y] > 0:
            r = rec(dec(t), gyr=gyr + 1, **{key: True})
            if r is not None:
                return [("discard", t, key), *r]
    return None


COST_C = (
    X,
    F,
    H,
    P,
    W,
    Y,
    T,
    S,
    K,
    Q,
    L,
    C,
    R,
    M,
    G,
)  # 指標 C で《シエロ》②のコストにする順 (《煌めき》は最後)


def simulate(cards, metric, rng):
    deck = cards[:]
    rng.shuffle(deck)
    hand = [0] * NT
    for t in deck[:5]:
        hand[t] += 1
    deck = deck[5:]
    st = dict(
        field=0,
        cielo=False,
        ns=False,
        c3=False,
        s3=False,
        k3=False,
        q2=False,
        kira2=False,
        h_used=False,
        p_used=False,
        w_used=False,
        mf=0,
        mu=0,
        gyr=0,
        gys=0,
        gyk=0,
        chosen=set(),
    )

    def ss(t):
        st["field"] += 1
        if t == C:
            st["cielo"] = True
        if st["field"] < 2 and t in (L, R):
            draw(1)  # ラピ②・キャロル③

    def draw(n):
        got = [deck.pop(0) for _ in range(min(n, len(deck)))]
        for t in got:
            hand[t] += 1
        for t in got:
            if t in MON and st["field"] < 2:
                hand[t] -= 1
                ss(t)

    def junk():
        js = [X] + ([G] if metric == "A" else [])
        return next((t for t in js if hand[t] > 0), None)

    def det_ok():
        return det_reachable(
            list(hand),
            st["field"],
            st["ns"],
            st["gyr"],
            st["mf"],
            st["mu"],
            frozenset(st["chosen"]),
            set(deck),
            st["s3"],
            st["k3"],
            st["q2"],
        )

    def do_det():
        """確実な手段を1つ実行する (2体に届く順を探して最初の一手)。"""
        # 単純に: 召喚 -> シエロ② -> 星々 -> 街の引き直し -> 死者蘇生 -> 捨てて蘇生
        # の順で、届くものを使う
        for act in ("ns", "cielo", "star", "town", "revive", "discard"):
            if try_act(act, det_only=True):
                return True
        return False

    def try_act(act, det_only=False):
        if act == "ns" and hand[R] > 0 and not st["ns"]:
            hand[R] -= 1
            st["ns"] = True
            st["field"] += 1
            if st["field"] < 2:
                draw(1)
            return True
        if act == "cielo" and hand[C] > 0:
            hand[C] -= 1
            c = junk()
            if c is None and st["mf"] > 0 and st["mu"] > 0:
                st["mf"] -= 1
                st["mu"] -= 1
                ss(C)
                return True
            if c is None and det_only:
                c = next(
                    (
                        t
                        for t in (
                            COST_C if metric == "C" else (F, H, P, W, Y, G, T, X, S, K, Q, L, C, R)
                        )
                        if hand[t] > 0
                    ),
                    None,
                )
                if c is None and st["mf"] > 0:
                    st["mf"] -= 1
                    st["mu"] = max(0, st["mu"] - 1)
                    ss(C)
                    return True
            if c is None:
                hand[C] += 1
                return False
            hand[c] -= 1
            ss(C)
            return True
        if act == "star" and hand[T] > 0:
            prefs = (L, R, C, S, K, Q) if det_only else (L, R, C)
            pick = next((t for t in prefs if t not in st["chosen"] and t in deck), None)
            if pick is None and metric == "B" and G not in st["chosen"] and G in deck:
                pick = G
            if pick is None:
                return False
            hand[T] -= 1
            st["chosen"].add(pick)
            deck.remove(pick)
            deck.insert(0, pick)
            draw(1)
            return True
        if act == "town" and st["mf"] > st["mu"]:
            t = next((t for t in (L, R, S, K, Q, C) if hand[t] > 0), None)
            if t is None:
                return False
            hand[t] -= 1
            st["mu"] += 1
            deck.insert(0, t)
            draw(1)
            return True
        if act == "revive" and hand[Y] > 0 and st["gyr"] > 0:
            hand[Y] -= 1
            st["gyr"] -= 1
            st["field"] += 1
            return True
        if act == "discard":
            for t, key in ((Q, "q2"), (K, "k3"), (S, "s3")):
                if hand[t] > 0 and not st[key]:
                    hand[t] -= 1
                    st[key] = True
                    st["gyr"] += 1
                    draw(1)
                    return True
        return False

    def apply(move):
        kind = move[0]
        if kind == "ns":
            hand[R] -= 1
            st["ns"] = True
            st["field"] += 1
            if st["field"] < 2:
                draw(1)
        elif kind == "cielo":
            hand[C] -= 1
            if move[1] == "town":
                st["mf"] -= 1
                st["mu"] = max(0, st["mu"] - 1)
            else:
                hand[move[1]] -= 1
            ss(C)
        elif kind == "star":
            t = move[1]
            hand[T] -= 1
            st["chosen"].add(t)
            deck.remove(t)
            deck.insert(0, t)
            draw(1)
        elif kind == "town":
            t = move[1]
            hand[t] -= 1
            st["mu"] += 1
            deck.insert(0, t)
            draw(1)
        elif kind == "revive":
            hand[Y] -= 1
            st["gyr"] -= 1
            st["field"] += 1
        elif kind == "discard":
            hand[move[1]] -= 1
            st[move[2]] = True
            st["gyr"] += 1
            draw(1)

    while st["field"] < 2:
        if hand[M] > 0:
            hand[M] -= 1
            st["mf"] += 1
            continue
        if metric == "C":
            path = det_path(
                list(hand),
                st["field"],
                st["ns"],
                st["gyr"],
                st["mf"],
                st["mu"],
                frozenset(st["chosen"]),
                set(deck),
                st["s3"],
                st["k3"],
                st["q2"],
                COST_C,
            )
            if path:
                apply(path[0])
                continue
        elif det_ok():
            st["field"] = 2
            break
        # ランダムなドローを、確実な手段をなるべく減らさない順に使う
        if st["cielo"] and not st["c3"]:
            st["c3"] = True
            draw(1)
            continue
        if hand[W] > 0 and not st["w_used"]:
            hand[W] -= 1
            st["w_used"] = True
            draw(1)
            continue  # 発動して1000LPでドロー
        if hand[P] > 0 and not st["p_used"] and len(deck) >= 12:
            hand[P] -= 1
            st["p_used"] = True
            del deck[:10]
            draw(2)
            continue
        if st["gys"] > 0:
            st["gys"] -= 1
            draw(1)
            continue
        if st["gyk"] > 0 and not st["kira2"]:
            st["gyk"] -= 1
            st["kira2"] = True
            draw(1)
            continue
        if hand[F] > 0 and (G in deck or T in deck):
            hand[F] -= 1
            if G in deck and (metric == "A" or T not in deck):
                deck.remove(G)
                st["gyk"] += 1
            else:
                deck.remove(T)
                st["gys"] += 1
            continue
        if try_act("ns"):
            continue
        if try_act("star"):
            continue
        if st["mf"] > st["mu"] and (hand[L] > 0 or (hand[R] > 0 and st["ns"])):
            t = L if hand[L] > 0 else R  # 街で引き直して特殊召喚 -> ラピ②・キャロル③で1枚ドロー
            hand[t] -= 1
            st["mu"] += 1
            deck.insert(0, t)
            draw(1)
            continue
        if try_act("cielo"):
            continue
        if st["mf"] > st["mu"] and junk() is not None:
            hand[junk()] -= 1
            st["mu"] += 1
            draw(1)
            continue
        if hand[H] > 0 and not st["h_used"]:
            lv7 = next((t for t in (Q, K, S, L, C, R) if hand[t] > 0), None)
            if lv7 is not None:
                hand[H] -= 1
                hand[lv7] -= 1
                st["h_used"] = True
                draw(2)
                continue
        if try_act("discard"):
            continue
        if do_det():
            continue
        break
    if metric == "C" and st["field"] >= 2:
        nomo_draw = True
        while hand[G] == 0:
            if st["cielo"] and not st["c3"]:
                st["c3"] = True
                draw(1)
                continue
            if st["mf"] > st["mu"]:
                st["mu"] += 1
                draw(1)
                continue  # 《眠らない街》②: 《ノーモアベット》がいるので1枚ドロー
            if nomo_draw:
                nomo_draw = False
                draw(1)
                continue  # 《ノーモアベット》のX素材を取り除いて1枚ドロー
            if hand[W] > 0 and not st["w_used"]:
                hand[W] -= 1
                st["w_used"] = True
                draw(1)
                continue
            if hand[P] > 0 and not st["p_used"] and len(deck) >= 12:
                hand[P] -= 1
                st["p_used"] = True
                del deck[:10]
                draw(2)
                continue
            if st["gys"] > 0:
                st["gys"] -= 1
                draw(1)
                continue
            if st["gyk"] > 0 and not st["kira2"]:
                st["gyk"] -= 1
                st["kira2"] = True
                draw(1)
                continue
            if hand[T] > 0 and G in deck and G not in st["chosen"]:
                hand[T] -= 1
                st["chosen"].add(G)
                deck.remove(G)
                deck.insert(0, G)
                draw(1)
                continue
            if hand[F] > 0 and T in deck:
                hand[F] -= 1
                deck.remove(T)
                st["gys"] += 1
                continue
            break
        return hand[G] > 0, ()
    ok = st["field"] >= 2 or (metric == "B" and hand[G] > 0)
    return ok, ()


def cards_of(comp):
    out = []
    for t, n in enumerate(comp):
        out += [t] * n
    return out


def run(comp, metric, n, seed=1):
    rng = random.Random(seed)
    cards = cards_of(comp)
    ok = sum(simulate(cards, metric, rng)[0] for _ in range(n))
    return ok / n
