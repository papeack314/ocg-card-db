"""アマゾネス戦 (2027年1月の入賞構築) の、後攻の1ターン目とサイドの比べ (2027-01-02)。

run_2027_matchups.py の後攻は「止まる」を高く数えていた。ocgsim で確かめた次の点を入れて作り直した:
  - 《蹴殺の舞い》《王女》も1枚で動き出せる (初動は14枚ではなく17枚)。
  - 手札の《救出劇》は、場にアマゾネスかハーピィ・レディがいれば、セットしたターンに使える。
    止められた1体を戻して、もう一度動ける。
  - 手札の《魅惑の舞い》②をチェーンして、《ヴェーラー》《泡影》《しぐれ》の対象を手札に戻せる。
    その効果は無効にならない (《うらら》はかわせない)。
後攻: 相手の動き出しを1つずつ、こちらの手札誘発で止めていく。残ったものを段階にする。
  0 = セットなし、1 = セット1枚、2 = セット2枚、3 = 《パーフェクトロン》まで (最大)。
  止められずに通ると3。途中で引いた手札誘発・《シェーナ》・《ラピ》と、《ニビル》で
  1段ずつ下がる。
  《G》・《フワロス》・《スクイーズ》①は、相手の《うらら》1枚で1つ止まる。
  引く枚数は EARLY・LATE (仮定)。
  返しの自分のターンに、相手の《うらら》《粉砕》《ヴェーラー》《泡影》の数だけドローを止められて、
  レベル7を2体並べられるかを nomobe_mc_tw.simulate で測る。
勝率: 段階ごとの勝率 (1 はユーザーの五分、2・3 はほぼ負け、0 は Claude が置いた65%) を、
  2体並べられたかどうかで分けて使う (MID)。《宇宙》《わらし》を持っているときの値は仮定なので、
  3通りで比べる (WINS)。
  3 の《宇宙》は《ディセーブルム》②で無効にされる。《わらし》(モンスター効果) は通る。
  相手の1ターン目の《わらし》は、《救出劇》②に当てて《スカルデット》を止める分を数える
  (相手が召喚権を使っていて、ほかの初動がないときだけ。再生で確認)。
先攻: run_sansen_side.py に、《紅蓮の指名者》と、《魅惑の舞い》で1枚かわされる分を足した。
使い方: N=6000 OPP=アマゾネス python3 run_amazoness_2027.py [second|first]
"""

import os
import random
import sys
from collections import Counter

MODE = sys.argv.pop(1) if len(sys.argv) > 1 else "second"
N = int(os.environ.get("N", "6000"))

import nomobe_mc_tw as own  # noqa: E402
import run_2027_matchups as mu  # noqa: E402
import run_opp_turn_draws as draws  # noqa: E402
import run_sansen_side as side  # noqa: E402
from nomobe_prob import C, F, G, K, L, M, P, Q, R, S, T, X, Y  # noqa: E402

OPP = dict(
    呪印=3, 戦士長=3, 蹴殺=2, 王女=1, 魅惑=3, 叫声=3, 増援=1, 三面鏡=1, 羅刹=2, 救出劇=3
) | dict(うらら=2, G=1, 泡影=3, ヴェーラー=3, 粉砕=3, わらし=3, うさぎ=2, ニビル=1)
CODE = dict(C=C, S=S, K=K, L=L, R=R, Q=Q, T=T, M=M, 煌めき=G, Y=Y, F=F, P=P, 三戦=own.TW)
MAIN = dict(C=3, S=3, K=3, L=3, R=3, Q=3, T=3, M=3, 煌めき=3, Y=2, F=1, P=1)
MAIN |= dict(うらら=2, G=1, ヴェーラー=3, しぐれ=1, ニビル=2)
BASE4 = dict(煌めき=2, Y=1, F=1)  # ユーザーの「基本の4枚」
OUT6 = BASE4 | dict(ニビル=2)
PLANS = {  # (抜く札, 入れる札)
    "1戦目 (入れ替えなし)": ({}, {}),
    "6枚: わらし3・宇宙3": (OUT6, dict(わらし=3, 宇宙=3)),
    "6枚: わらし3・フワロス2・宇宙1": (OUT6, dict(わらし=3, フワロス=2, 宇宙=1)),
    "5枚: わらし2・宇宙3 (ニビル1)": (BASE4 | dict(ニビル=1), dict(わらし=2, 宇宙=3)),
    "5枚: わらし3・宇宙2 (ニビル1)": (BASE4 | dict(ニビル=1), dict(わらし=3, 宇宙=2)),
    "4枚: わらし1・宇宙3": (BASE4, dict(わらし=1, 宇宙=3)),
    "4枚: わらし2・宇宙2": (BASE4, dict(わらし=2, 宇宙=2)),
    "4枚: わらし3・宇宙1": (BASE4, dict(わらし=3, 宇宙=1)),
    "4枚: わらし1・フワロス1・宇宙2": (BASE4, dict(わらし=1, フワロス=1, 宇宙=2)),
    "4枚: わらし2・フワロス2": (BASE4, dict(わらし=2, フワロス=2)),
    "4枚: フワロス2・宇宙2": (BASE4, dict(フワロス=2, 宇宙=2)),
    "4枚: フワロス1・宇宙3": (BASE4, dict(フワロス=1, 宇宙=3)),
    "4枚: 三戦2・宇宙2": (BASE4, dict(三戦=2, 宇宙=2)),
    "4枚: 泡影2・宇宙2": (BASE4, dict(泡影=2, 宇宙=2)),
    "6枚: 泡影3・しぐれ2・宇宙1": (OUT6, dict(泡影=3, しぐれ=2, 宇宙=1)),
}
EARLY = dict(G=4, Q=4, フワロス=2)  # セットがそろう前に引く枚数 (通った後)
LATE = dict(G=5, Q=4, フワロス=6)  # 最後まで続けた場合に、その後で引く枚数
# WIN[状態] = (2体並べられた, 並べられなかった)。状態は段階と、段階2で《宇宙》《わらし》があるとき
MID = {0: (0.75, 0.35), 1: (0.60, 0.25), 2: (0.12, 0.02), 3: (0.03, 0.00)}
MID |= {"宇宙": (0.40, 0.10), "わらし": (0.30, 0.05), "最大・わらし": (0.06, 0.01)}
WINS = {
    "中": MID,
    "捲り札が弱い": MID | {"宇宙": (0.20, 0.05), "わらし": (0.15, 0.02)},
    "捲り札が強い": MID | {"宇宙": (0.60, 0.25), "わらし": (0.50, 0.15)},
    "わらしが宇宙と同じ": MID | {"わらし": (0.40, 0.10), "最大・わらし": (0.10, 0.02)},
}


def state(stage, me, left):
    """《宇宙》 clears the sets; 《わらし》 stops 《羅刹の陣》, even through 《ディセーブルム》."""
    if stage == 3:
        return "最大・わらし" if me["わらし"] else 3
    if stage == 2 and me["宇宙"]:
        return 1 if me["わらし"] else "宇宙"
    if stage == 2 and me["わらし"]:
        return "わらし"
    if stage == 1 and (me["宇宙"] or (me["わらし"] and left == "羅刹")):
        return 0
    return stage


class Fixed:
    """An rng for simulate() that keeps the order of the cards (they are shuffled already)."""

    def shuffle(self, _):
        pass


def attempts(h, st):
    """The next way to get going, as (event, kind): kind ns = from a Normal Summon."""
    body, used, ns = st["body"], st["used"], st["ns"]
    if h["呪印"] and not ns and "呪印" not in used:
        return "呪印", "ns", "呪印"
    if h["戦士長"] and "戦士長" not in used and body != "M":
        return "戦士長", "ss", "戦士長"
    if st["蹴殺を加えた"] and "蹴殺" not in used:
        return "蹴殺", "ss", None
    if h["叫声"] and "叫声" not in used:
        if "蹴殺" not in used:
            return "蹴殺", "ss", "叫声"
        if "戦士長" not in used and body != "M":
            return "戦士長", "ss", "叫声"
        if not ns and "呪印" not in used:
            return "呪印", "ns", "叫声"
    if h["増援"]:
        if "蹴殺" not in used:
            return "蹴殺", "ss", "増援"
        if not ns and "呪印" not in used:
            return "呪印", "ns", "増援"
    if body and (h["救出劇"] or st["セット"]) and "救出劇" not in used:
        return "救出劇", "ss", "救出劇" if h["救出劇"] else None
    for c in ("蹴殺", "王女"):
        if h[c] and not ns and c not in used:
            return c, "ns", c
    for c in ("魅惑", "三面鏡"):
        if h[c] and "魅惑" not in used and (body or not ns):
            return "魅惑", "ss" if body else "ns", c
    return None


def opp_turn(h, me):
    """Play the opponent's first turn against our hand. Returns (stage, left):
    left = the last set card, or 薄い / 厚い (see below) when the line was not stopped."""
    st = {"body": None, "used": set(), "ns": False, "セット": 0, "蹴殺を加えた": False}
    u, sg = min(1, me["うらら"]), min(1, me["しぐれ"])
    forced = None
    while True:
        a = forced or attempts(h, st)
        forced = None
        if a is None:
            break
        event, kind, card = a
        if card:
            h[card] -= 1
            if card == "叫声":
                st["used"].add("叫声")
        st["used"].add(event)
        st["ns"] |= kind == "ns"
        targeted = None
        if event in ("戦士長", "蹴殺", "魅惑", "救出劇") and kind == "ss" and sg:
            targeted = "しぐれ"
        elif me["ヴェーラー"] + me["泡影"]:
            targeted = "ヴェーラー" if me["ヴェーラー"] else "泡影"
        # 《うらら》 first when it is the surer answer, or when nothing else is left
        if u and (targeted is None or (event == "呪印" and targeted != "しぐれ")):
            u = 0
            me["うらら"] -= 1
            if card not in ("叫声", "増援", "三面鏡"):
                st["body"] = "M" if event == "魅惑" else st["body"] or "A"
            continue
        if targeted is None:
            more = any(h[c] for c in ("魅惑", "叫声", "増援", "三面鏡", "戦士長"))
            # the fourth body of 《スカルデット》 comes from the 《救出劇》② that 《わらし》 stops,
            # unless a Normal Summon or another starter is left (replayed in ocgsim)
            return 3, "薄い" if st["ns"] and event != "魅惑" and not more else "厚い"
        me[targeted] -= 1
        sg -= targeted == "しぐれ"
        if event not in ("魅惑", "救出劇") and h["魅惑"] and "魅惑" not in st["used"]:
            h["魅惑"] -= 1  # 《魅惑の舞い》② in the chain: the target is gone, the effect resolves
            st["body"] = "M"
            if event == "呪印":
                st["蹴殺を加えた"] = True
            else:
                st["セット"] = 1
            forced = ("魅惑", "ss", None)
            continue
        st["body"] = "M" if event == "魅惑" else st["body"] or "A"
    sets = [c for c, n in (("救出劇", h["救出劇"] + st["セット"]), ("羅刹", h["羅刹"])) if n]
    return (len(sets) if st["used"] else 0), sets[-1] if sets and st["used"] else None


def second(plan, rng):
    out, inn = PLANS[plan]
    main = Counter(MAIN) - Counter(out) + Counter(inn)
    assert sum(main.values()) == 40, (plan, sum(main.values()))
    mine, theirs = list(main.elements()), list(Counter(OPP).elements())
    level, built0, total = Counter(), 0, Counter()
    for _ in range(N):
        cards = rng.sample(mine, 40)
        me, rest = Counter(cards[:5]), cards[5:]
        h = Counter(rng.sample(theirs, 5))
        engines = [e for e in ("フワロス", "G", "Q") if me[e]]
        for e in engines:
            me[e] -= 1
        if engines and h["うらら"]:
            h["うらら"] -= 1
            engines.pop()  # they stop the strongest: 《スクイーズ》, 《G》, 《フワロス》
        stage, left = opp_turn(h, me)
        field = []
        if stage == 3:
            got = Counter()
            todo = sum(EARLY[e] for e in engines)
            while todo and rest:
                todo -= 1
                t = rest.pop(0)
                if t in "CSKLR" and len(field) < 5:
                    field.append(t)
                    todo += t in "LR"
                else:
                    got[t] += 1
            down = min(1, got["うらら"]) + got["ヴェーラー"] + min(1, got["しぐれ"])
            down += ("S" in field) + ("L" in field and len(field) >= 2)
            big = me["ニビル"] + got["ニビル"] > 0
            if not big and left == "薄い" and me["わらし"] + got["わらし"]:
                big = True
                (me if me["わらし"] else got)["わらし"] -= 1
            stage = max(0, stage - down - big)
            left = "救出劇"
            for c in ("うらら", "ヴェーラー", "しぐれ"):
                got[c] = 0
            me += got
            for _ in range(sum(LATE[e] for e in engines) if stage else 0):
                if rest:
                    me[rest.pop(0)] += 1
        level[stage] += 1
        if rest:
            me[rest.pop(0)] += 1
        # our turn: their hand traps stop our draws
        hits = min(1, h["うらら"]) + min(1, h["粉砕"]) + h["ヴェーラー"] + h["泡影"]
        hit = "none" if not hits else "urara" if h["うらら"] + h["ヴェーラー"] else "trap"
        hand = [CODE.get(t, X) for t in me.elements()]
        own.HAND = len(hand)
        pile = hand + [CODE.get(t, X) for t in rest]
        ok = bool(field) or own.simulate(pile, hit, Fixed(), full=True, hits=hits)[0]["field"] >= 2
        if stage == 0:
            built0 += ok
        key = state(stage, me, left)
        for name, win in WINS.items():
            total[name] += win[key][not ok]
    return [level[k] / N for k in range(4)], built0 / max(1, level[0]), [total[k] / N for k in WINS]


# 《ニビル》2 の枠 (先攻・サイド後)。泡影は《ヴェーラー》と同じと数える
FIRST = {
    "ニビル2のまま": (["ニビル"] * 2, 0),
    "デッキロック2": (["デッキロック"] * 2, 0),
    "泡影2": (["ヴェーラー"] * 2, 0),
    "三戦2": ([], 2),
    "三戦1・紅蓮1": (["紅蓮"], 1),
    "デッキロック1・紅蓮1": (["デッキロック", "紅蓮"], 0),
    "泡影1・紅蓮1": (["ヴェーラー", "紅蓮"], 0),
}


def first(name, plan, rng):
    """side.play with 《紅蓮の指名者》 and with one answer lost to 《魅惑の舞い》②."""
    opp, lines, live = side.OPPS[name]
    extra, k = FIRST[plan]
    labels = side.BASE + extra
    comp = own.comp(**dict(own.RM, Y=2, X=len(labels), TW=k))
    cards = [t for t, n in enumerate(comp) for _ in range(n)]
    deck = list((opp - Counter(x=live) + Counter(誘発=live)).elements())
    own.HAND, out = 5, Counter()
    for _ in range(N):
        rng.shuffle(deck)
        hand, rest = Counter(deck[:5]), deck[5:]
        first_hit = next((t for t in ("うらら", "止", "罠", "誘発") if hand[t]), None)
        hit = {None: "none", "誘発": "G", "罠": "trap"}.get(first_hit, "urara")
        if first_hit:
            hand[first_hit] -= 1
        if hit == "trap" and hand["誘発"]:
            hit = "urara"
        b = draws.Board(labels, rng, hit, cards)
        if not b.ok:
            continue
        out["成立"] += 1
        if b.peek and hand["大義賊"]:
            hand["大義賊"] -= 1
            rest.append("大義賊")
            rng.shuffle(rest)
        lock, lotus = bool(b.hand["デッキロック"]), bool(b.hand["紅蓮"])
        used = b.opponent_turn()
        traps = Counter({t: b.held[t] for t in ("うらら", "ヴェーラー", "しぐれ")})
        traps["うらら"] = min(1, traps["うらら"])
        traps["戻す"] = used["モンスターを戻す"] + used["ジャックポットで戻す"]
        hand[rest[0]] += 1

        def holds(h, traps=traps, rest=rest, b=b, lock=lock):
            h, pile = h.copy(), iter(rest[1:])
            t = traps.copy()
            if name == "アマゾネス" and h["魅惑"]:
                dodge = next((c for c in ("しぐれ", "戻す", "ヴェーラー") if t[c]), None)
                if dodge:
                    t[dodge] -= 1
            found = lines(h, lambda x: x.update([next(pile)]), lock)
            found = [(n, s | ({"戻す"} if j is True else set()), j) for n, s, j in found]
            return mu.stopped(found, t, b.kira or b.wall)

        robber = hand["大義賊"]
        kept = holds(hand)
        if lotus:
            out["紅蓮あり"] += 1
            kept = kept or any(holds(hand - Counter([c])) for c in list(hand))
        out["残る"] += kept
        out["大義賊"] += bool(robber) and not kept
    return [out[k] / N for k in ("成立", "残る", "大義賊", "紅蓮あり")]


if __name__ == "__main__":
    if MODE == "second":
        print("後攻の入れ替え\tセット0 / 1 / 2 / 最大\tセット0のとき2体並ぶ\t" + " / ".join(WINS))
        part, of = map(int, os.environ.get("PART", "0/1").split("/"))
        for plan in list(PLANS)[part::of]:
            lv, b0, w = second(plan, random.Random(11))
            cells = [
                " / ".join(f"{x:.0%}" for x in lv),
                f"{b0:.0%}",
                " / ".join(f"{x:.1%}" for x in w),
            ]
            print(f"{plan}\t" + "\t".join(cells), flush=True)
    elif MODE == "first":
        names = [n for n in side.OPPS if os.environ.get("OPP", "") in n]
        for name in names:
            for plan in FIRST:
                r = first(name, plan, random.Random(12))
                print(f"{name} / {plan}\t" + "\t".join(f"{x:.1%}" for x in r), flush=True)
