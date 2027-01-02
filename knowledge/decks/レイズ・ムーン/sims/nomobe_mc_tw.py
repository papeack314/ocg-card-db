"""先攻1ターン目に、レベル7のレイズ・ムーン2体 (ノーモアベット) を作れる確率のモデル。

《レイズ・ムーンの瞬き》を足した。nomobe_mc_c.py の simulate (指標 A) を元に、
次を足した (2026-12-29)。

- 瞬き (TW): 相手がこのターンにモンスター効果を発動していれば、1枚目で2枚ドロー
  (このカード名の「2枚ドロー」は1ターンに1度)。先攻1ターン目は相手の場にカードが
  ないので、戻す方は使えない。2枚目以降と、条件を満たさない瞬きは、ほかの使わない札 (X)
  と同じく《シエロ》②・《眠らない街》②のコストにだけ使う。
- 相手の妨害 (opp):
  - "none": 相手はこちらのターンにモンスター効果を使わない。瞬きは使えない。
  - "G": 相手は《増殖するG》などを、こちらが動き始めたときに使う。こちらの手順は
    止まらず、瞬きはすぐ使える。
  - "trap": 下の "urara" と同じ所を罠 (《無限泡影》《聖王の粉砕》) で止める。瞬きは使えない。
  - "urara": 相手は《灰流うらら》(か、場のドローの効果への《エフェクト・ヴェーラー》) を、
    こちらの最初のドローの効果に使う。そのドローは行われない。その後、瞬きを使える。
- 瞬きの2枚ドローは、使えるようになったらすぐ使う (純粋に手札が1枚増える)。
  引いたレイズ・ムーンは①で特殊召喚する。

数えないもの: ニビル (2体ではリリースされない)、相手の2枚目の手札誘発、
ノーモアベットを作った後の盤面の強さ。
後攻の代わりに、手札を6枚にして測れる (相手の盤面の妨害は数えない。2026-12-29)。
使い方: python3 nomobe_mc_tw.py [試行回数] [後攻]
"""

import random
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import nomobe_mc_c as base
from nomobe_prob import MON, C, F, G, H, K, L, M, P, Q, R, S, T, X, Y

W = 14  # チキンレース (使わない)
TW = 15  # 瞬き
NT = 16
HAND = 5  # 初手の枚数。後攻の代わりに測るときは 6
base.NT = NT  # det_reachable の《シエロ》②のコストの候補に瞬きを含める
det_path = base.det_path
COST = (X, TW, G, F, H, P, W, Y, T, S, K, Q, L, C, R, M)  # 《シエロ》②のコストにする順
# 手札誘発 (X) をなるべく残すときの順 (full=True。ユーザーの動かし方、2027-01-02)
COST_KEEP = (L, S, K, R, H, W, F, Y, Q, C, P, T, M, TW, G, X)


def simulate(cards, opp, rng, full=False, hits=1):
    """full=True なら、手札誘発を残す順でコストを払い、2体を並べた時点の状態
    (st, 手札, 残りのデッキ) を返す。hits = opp が "urara"・"trap" のとき、止められるドローの数。"""
    deck = cards[:]
    rng.shuffle(deck)
    hand = [0] * NT
    for t in deck[:HAND]:
        hand[t] += 1
    deck = deck[HAND:]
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
        mf=0,
        mu=0,
        gyr=0,
        gys=0,
        gyk=0,
        chosen=set(),
        live=(opp == "G"),
        urara=hits if opp in ("urara", "trap") else 0,
        tw_used=False,
        types=[],
    )

    def ss(t):
        st["field"] += 1
        st["types"].append(t)
        if t == C:
            st["cielo"] = True
        if st["field"] < 2 and t in (L, R):
            draw(1)  # ラピ②・キャロル③

    def draw(n):
        if st["urara"]:
            st["urara"] -= 1
            if opp == "urara":
                st["live"] = True  # 相手がモンスター効果 (うらら) を発動した
            return
        got = [deck.pop(0) for _ in range(min(n, len(deck)))]
        for t in got:
            hand[t] += 1
        for t in got:
            if t in MON and st["field"] < 2:
                hand[t] -= 1
                ss(t)

    def junk():
        if full:  # 《シェーナ》《クルーシェ》の2枚目、召喚権の後の《キャロル》から先に払う
            spare = (
                (S, hand[S] > (not st["s3"])),
                (K, hand[K] > (not st["k3"])),
                (R, hand[R] > (not st["ns"])),
                (L, hand[L] > 0 and st["mf"] <= st["mu"]),
            )
            pick = next((t for t, ok in spare if ok), None)
            if pick is not None:
                return pick
            if hand[TW] > 0 and not st["live"]:
                return TW
            return next((t for t in (X, G) if hand[t] > 0), None)
        return next((t for t in (X, TW, G) if hand[t] > 0), None)

    def apply(move):
        kind = move[0]
        if kind == "ns":
            hand[R] -= 1
            st["ns"] = True
            st["field"] += 1
            st["types"].append(R)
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
            st["types"].append(Q)
        elif kind == "discard":
            hand[move[1]] -= 1
            st[move[2]] = True
            st["gyr"] += 1
            draw(1)

    def try_act(act, det_only=False):
        if act == "ns" and hand[R] > 0 and not st["ns"]:
            hand[R] -= 1
            st["ns"] = True
            st["field"] += 1
            st["types"].append(R)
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
                    (t for t in (F, H, P, W, Y, G, T, X, TW, S, K, Q, L, C, R) if hand[t] > 0), None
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
            prefs = (L, R, C, S, K) if det_only else (L, R, C)
            pick = next((t for t in prefs if t not in st["chosen"] and t in deck), None)
            if pick is None:
                return False
            hand[T] -= 1
            st["chosen"].add(pick)
            deck.remove(pick)
            deck.insert(0, pick)
            draw(1)
            return True
        if act == "town" and st["mf"] > st["mu"]:
            t = next((t for t in (L, R, S, K, C) if hand[t] > 0), None)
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
            st["types"].append(Q)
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

    def do_det():
        for act in ("ns", "cielo", "star", "town", "revive", "discard"):
            if try_act(act, det_only=True):
                return True
        return False

    while st["field"] < 2:
        if hand[M] > 0:
            hand[M] -= 1
            st["mf"] += 1
            continue
        sure = None
        if full:  # 確実に出せるなら、2枚ドローに使わずに残す (《三戦の才》で手札を見るため)
            sure = det_path(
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
                COST_KEEP,
            )
        if st["live"] and hand[TW] > 0 and not st["tw_used"] and not sure:
            hand[TW] -= 1
            st["tw_used"] = True
            draw(2)
            continue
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
            COST_KEEP if full else COST,
        )
        if path:
            apply(path[0])  # 確実に届く手順を1手ずつ実行する (ドローを含む手は、うららで止まりうる)
            continue
        if st["cielo"] and not st["c3"]:
            st["c3"] = True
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
        if hand[F] > 0 and (G in deck or T in deck):
            hand[F] -= 1
            if G in deck:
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
            t = L if hand[L] > 0 else R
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
    return (st, hand, deck) if full else st["field"] >= 2


def comp(**kw):
    c = [0] * NT
    names = dict(C=C, S=S, K=K, L=L, R=R, Q=Q, T=T, M=M, G=G, Y=Y, F=F, X=X, H=H, P=P, TW=TW)
    for k, v in kw.items():
        c[names[k]] = v
    assert sum(c) == 40, sum(c)
    return c


def run(c, opp, n, seed=1):
    rng = random.Random(seed)
    cards = [t for t, k in enumerate(c) for _ in range(k)]
    return sum(simulate(cards, opp, rng) for _ in range(n)) / n


# 2027-01 の想定のメイン: ドロールの枠を《無限泡影》(モデルでは X) にしたもの。
# X = うらら2・G1・ヴェーラー3・ニビル2・泡影1
RM = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, G=3, F=1, P=1)
BUILDS = {
    "瞬き0 (X9・Y2)": dict(RM, Y=2, X=9),
    "瞬き1 (X→瞬き)": dict(RM, Y=2, X=8, TW=1),
    "瞬き2 (X2→瞬き)": dict(RM, Y=2, X=7, TW=2),
    "瞬き3 (X3→瞬き)": dict(RM, Y=2, X=6, TW=3),
    "瞬き1 (死者蘇生→瞬き)": dict(RM, Y=1, X=9, TW=1),
    "瞬き2 (死者蘇生2種→瞬き)": dict(RM, Y=0, X=9, TW=2),
    "死者蘇生1・瞬き0 (参考)": dict(RM, Y=1, X=10),
    "死者蘇生0・瞬き0 (参考)": dict(RM, Y=0, X=11),
    # 90% を保つ案 (2026-12-29): 手札誘発を1枚 (ニビル1) 減らす
    "死者蘇生2・瞬き1・手札誘発8": dict(RM, Y=2, X=8, TW=1),
    "死者蘇生1・瞬き1・壺2・手札誘発8": dict(RM, Y=1, X=8, TW=1, P=2),
    "死者蘇生1・瞬き1・副葬2・手札誘発8": dict(RM, Y=1, X=8, TW=1, F=2),
    # 1/1〜1/22 (瞬きの発売前) の案 (2026-12-29): 通常の死者蘇生をほかのカードと替える
    "死者蘇生1・壺2 (死者蘇生→壺)": dict(RM, Y=1, X=9, P=2),
    "死者蘇生1・副葬2 (死者蘇生→副葬)": dict(RM, Y=1, X=9, F=2),
    "死者蘇生1・宝刀1 (死者蘇生→宝刀)": dict(RM, Y=1, X=9, H=1),
    # 死者蘇生→手札誘発10枚目は上の「死者蘇生1・瞬き0 (参考)」と同じ
}

# 後攻 (手札6枚) の比べ (2026-12-29)。サイド後は光と闇の後攻の入れ替え
# (煌めき2・マジックカード「死者蘇生」・副葬・ニビル2 → わらし2・うさぎ2・宇宙2)
POST = dict(RM, G=1, F=0)
BUILDS_GOKOU = {
    "1戦目 死者蘇生2種": dict(RM, Y=2, X=9),
    "1戦目 死者蘇生→瞬き": dict(RM, Y=1, X=9, TW=1),
    "サイド後 死者蘇生1": dict(POST, Y=1, X=13),
    "サイド後 瞬き1": dict(POST, Y=0, X=13, TW=1),
}

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50000
    builds = BUILDS
    if len(sys.argv) > 2 and sys.argv[2] == "後攻":
        HAND = 6
        builds = BUILDS_GOKOU
    print("構築\tnone\tG\turara")
    for name, kw in builds.items():
        c = comp(**kw)
        r = [run(c, opp, n) for opp in ("none", "G", "urara")]
        print(name + "\t" + "\t".join(f"{x:.4f}" for x in r), flush=True)
