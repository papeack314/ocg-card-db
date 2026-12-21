"""Simplified model of the Evil Twin deck: own turn 1, plus the interruptions left for turn 2.

It is written for speed (tens of thousands of states per second), so it is not a rules engine:

- Link arrows are treated roughly (``DOWN`` / ``SIDE``); zones are not tracked. Replay a route in
  ocgsim before calling it playable.
- A card is a short code (see ``N``). ``DR`` is any other card in the hand: a hand trap or a card
  that is only good as a discard. A drawn card also becomes ``DR``.
- A code in the graveyard with a trailing ``~`` was never properly Link Summoned and cannot be
  revived. On the opponent's turn a trailing ``^`` marks the same thing for a monster on the field.
- The new cards (ジェイル, テッキー, リリートゥ, レガシー) follow OCR text of PRIDE AND SOUL.

``search.py`` in the parent directory drives the functions listed under "interface" at the bottom.
"""

from __future__ import annotations

import itertools
from functools import cache

N = dict(
    KS="Liveキスキル",
    LS="Liveリィラ",
    KF="フロスト",
    LT="トリート",
    SW="スウィート",
    ML="マジカルーナ",
    KL="Liveキスキル・リィラ(Lv8)",
    EKL="Evilキスキル・リィラ(Lv8)",
    CR="紅涙",
    DS="デモンスミス",
    LU="ルリー",
    PP="パスフレーズ",
    TS="トラブルサン",
    EN="エントランス",
    PR="プレミアム",
    TR="詠聖",
    KY="憐歌",
    LG="レガシー",
    CH="チャレンジ",
    EG="イージーゲーム",
    DR="その他の手札",
    KD="ディール",
    LJ="ジェイル",
    EK="Evilキスキル",
    EL="Evilリィラ",
    TT="テッキー",
    SN="サニー",
    LL="リリートゥ",
    GR="グリフォン",
    AB="ア＝バオ",  # noqa: RUF001 (printed card name)
    RQ="鎮魂棺",
    SQ="大聖棺",
    AG="神聖棺",
    YM="ヤマ",
    LC="ラクリモーサ(融合)",
    LX="レクストレメンデ",
    DI="ディエスイレ",
    CS="シーザー",
    JB="ジャッジ・バスター",
    NB="ニビルトークン",
)
KIS = {"KS", "KF", "KL", "EKL", "KD", "EK", "LL"}
LIL = {"LS", "SW", "LT", "KL", "EKL", "LJ", "EL", "LL"}
LIVEM = {"KS", "LS", "KF", "SW", "LT", "ML", "KL"}
LIVES = {"TS", "EN", "PR"}
EVILM = {"KD", "LJ", "EK", "EL", "TT", "SN", "LL", "EKL"}
EVILT = {"LG", "CH", "EG"}
LINK = dict(KD=1, LJ=1, EK=2, EL=2, TT=2, SN=4, LL=4, GR=4, AB=4, RQ=1, SQ=2, AG=3, YM=2)
FUS = {"LC", "LX", "DI"}
XYZ = {"CS", "JB"}
EXK = set(LINK) | FUS | XYZ
LF = {"KD", "EK", "SN", "GR", "RQ", "SQ", "AG", "CR", "DS", "LU", "LC", "LX", "DI"}
FIEND = LF | {"LJ", "EL", "TT", "LL", "AB", "YM", "EKL", "CS", "JB"}
DARK2 = {"LS", "SW", "LT"}
LV6F = {"DS", "LC"}
DSM = {"CR", "DS", "RQ", "SQ", "AG", "LC", "LX", "DI", "TR", "KY"}
MONS = LIVEM | {"EKL", "CR", "DS", "LU"} | EXK
LD = MONS - {"CS"}  # light or dark monsters
# arrows: usable when in EMZ (down) / in a main zone (sideways)
DOWN = {"EK", "EL", "TT", "SN", "LL", "GR", "AB", "RQ", "SQ", "AG", "YM"}
SIDE = {"KD", "LJ", "EK", "EL", "SN", "LL", "GR", "AB"}
# Main deck builds (engine cards only; the other cards up to 40 are ``DR``). The order of the keys
# fixes the order of the deck when hands are sampled, so keep it to reproduce a seed.
BUILDS = {
    "デモンスミス型": {
        "KS": 3,
        "LS": 3,
        "KF": 1,
        "SW": 2,
        "LT": 0,
        "ML": 1,
        "KL": 0,
        "EKL": 0,
        "CR": 1,
        "DS": 1,
        "LU": 1,
        "TR": 1,
        "KY": 1,
        "PR": 0,
        "PP": 3,
        "TS": 3,
        "EN": 1,
        "LG": 1,
        "CH": 1,
        "EG": 0,
    },
    "純構築": {
        "KS": 3,
        "LS": 3,
        "KF": 1,
        "SW": 3,
        "LT": 0,
        "ML": 2,
        "KL": 0,
        "EKL": 0,
        "CR": 0,
        "DS": 0,
        "LU": 0,
        "TR": 0,
        "KY": 0,
        "PR": 0,
        "PP": 3,
        "TS": 3,
        "EN": 1,
        "LG": 1,
        "CH": 1,
        "EG": 0,
    },
}
EXTRA = dict(
    KD=1,
    LJ=1,
    EK=2,
    EL=2,
    TT=1,
    SN=1,
    LL=1,
    GR=1,
    AB=1,
    RQ=1,
    SQ=1,
    AG=1,
    YM=1,
    LC=1,
    LX=1,
    DI=1,
    CS=1,
    JB=1,
)
DK = tuple(BUILDS["デモンスミス型"])
W_LOCK = 2.0  # value of the lock of グリフォン② (decided by the operator, 2026-12-21)
DRAW = 0.5  # value of one draw (decided by the operator)
# ① of シーザー has no once-per-turn limit: up to two negations with its two materials, but only of
# activations that include a Special Summon. Counted 1 unless the opponent makes two of those.
W_CAESAR = 1.0
COUNT = ""  # "fw" / "g": keep states apart by the opponent's draws (フワロス / 増殖するG)
ML_SRC = {"KS", "LS", "KF", "SW", "LT", "KD", "LJ", "RQ", "EK", "EL", "CR"}


class S:
    """Mutable state. ``freeze`` gives the hashable tuple that the search keeps.

    mons: [code, in the EX monster zone, equipped codes, flags]; flags are n = negated,
    b = banished when it leaves, s = summoned by スウィート② (Extra Deck limited to Fiends while
    it is on the field).
    st: set cards; opt: used once-per-turn effects; pend: triggers waiting to be activated;
    lock: Extra Deck limit for the turn ("F" = Fiends only, "T" = Evil★Twin only);
    fw / g / nsum: Special Summons from the decks / all Special Summons / all summons.
    """

    __slots__ = (
        "ban",
        "deck",
        "ex",
        "fw",
        "g",
        "gy",
        "hand",
        "lock",
        "mons",
        "ns",
        "nsum",
        "opt",
        "pend",
        "st",
    )

    def freeze(s):
        return (
            tuple(sorted(s.hand)),
            tuple(s.deck[k] for k in DK),
            tuple(sorted(s.gy)),
            tuple(sorted(s.ban)),
            tuple(sorted(s.ex)),
            tuple(sorted((m[0], m[1], tuple(sorted(m[2])), m[3]) for m in s.mons)),
            tuple(sorted(s.st)),
            s.ns,
            tuple(sorted(s.opt)),
            tuple(sorted(s.pend)),
            s.lock,
            (s.fw if COUNT == "fw" else s.g if COUNT == "g" else 0),
            (s.fw, s.g, s.nsum),
        )


def thaw(t):
    s = S()
    s.hand = list(t[0])
    s.deck = dict(zip(DK, t[1], strict=True))
    s.gy = list(t[2])
    s.ban = list(t[3])
    s.ex = list(t[4])
    s.mons = [[m[0], m[1], list(m[2]), m[3]] for m in t[5]]
    s.st = list(t[6])
    s.ns = t[7]
    s.opt = set(t[8])
    s.pend = list(t[9])
    s.lock = t[10]
    s.fw, s.g, s.nsum = t[12]
    return s


def initial(hand, build="デモンスミス型"):
    """Start of own turn 1 with ``hand`` (codes)."""
    s = S()
    s.hand = list(hand)
    s.deck = dict(BUILDS[build])
    for k in s.hand:
        if k != "DR":
            s.deck[k] -= 1
    s.gy = []
    s.ban = []
    s.mons = []
    s.st = []
    s.pend = []
    s.opt = set()
    s.lock = ""
    s.ns = False
    s.fw = s.g = s.nsum = 0
    s.ex = [k for k, n in EXTRA.items() for _ in range(n)]
    return s.freeze()


def b(k):
    return k.rstrip("~")


def room(s):
    return sum(1 for m in s.mons if not m[1]) < 5


def on(s):
    return [m[0] for m in s.mons]


def stroom(s):
    return len(s.st) + sum(len(m[2]) for m in s.mons) < 5


def togy(s, k):
    s.gy.append(k)
    if k == "LX" and "LX3" not in s.opt:
        s.pend.append("LX3")


def leave(s, i, dest="gy"):
    m = s.mons.pop(i)
    for e in m[2]:
        s.gy.append(e)
    k = m[0]
    if k == "NB":
        return k
    if "b" in m[3]:
        s.ban.append(k)
    elif dest == "gy":
        togy(s, k)
    elif dest == "ban":
        s.ban.append(k)
    return k


def leavek(s, k, dest="gy"):
    for i, m in enumerate(s.mons):
        if m[0] == k:
            leave(s, i, dest)
            return True
    return False


TRIG = dict(KS="KS1", LS="LS1", EK="EK1", EL="EL1", LL="LL1", CR="CR1", ML="ML2")


def ss(s, k, src, emz=False, fl="", how=""):
    s.mons.append([k, emz, [], fl])
    s.nsum += 1
    if src != "ns":
        s.g += 1
        if src in ("deck", "ex"):
            s.fw += 1
    if k in TRIG and TRIG[k] not in s.opt:
        s.pend.append(TRIG[k])
    if how == "L" and k == "GR" and "GR1" not in s.opt:
        s.pend.append("GR1")
    if how == "F" and k in ("LC", "LX") and k + "1" not in s.opt:
        s.pend.append(k + "1")


def back(s, k):  # return to deck / extra deck
    k = b(k)
    if k in EXK:
        s.ex.append(k)
    elif k != "DR":
        s.deck[k] += 1


def hand_or_ex(s, k):
    (s.ex if k in EXK else s.hand).append(k)


def live_mon(s, k):
    return any(m[0] == k and "n" not in m[3] for m in s.mons)


def can_ex(s, k):
    if s.lock == "T" and k not in EVILM:
        return False
    if (s.lock == "F" or any("s" in m[3] for m in s.mons)) and k not in FIEND:
        return False
    if k == "RQ" and "RQss" in s.opt:
        return False
    return not (k in ("KD", "LJ") and k + "ls" in s.opt)


def fus_sets(pool, target):
    """index sets of pool (list of keys) that can fuse into target"""
    L = list(range(len(pool)))
    seen = set()
    out = []

    def add(c):
        sig = tuple(sorted(pool[i] for i in c))
        if sig not in seen:
            seen.add(sig)
            out.append(c)

    lf = [i for i in L if b(pool[i]) in LF]
    if target == "LC":
        for c in itertools.combinations(lf, 2):
            add(c)
    elif target == "LX":
        for i in L:
            if b(pool[i]) in FUS:
                for j in L:
                    if j != i and (b(pool[j]) in LINK or b(pool[j]) in FUS):
                        add((i, j))
    elif target == "DI":
        for i in L:
            if pool[i] == "DS":
                for c in itertools.combinations([x for x in lf if x != i], 2):
                    add((i, *c))
    return out


def effects(t):
    """Effects that can be activated: [(label, tags, src, cost, resolution)].

    tags say which hand trap can stop it: a = 灰流うらら, m = 無限泡影 / エフェクト・ヴェーラー
    (a monster effect on the field), w = 屋敷わらし, S = none (a summon or a set). src = code of
    the monster on the field, or None. A label of "" declines an optional trigger.
    """
    s0 = thaw(t)
    out = []

    def E(label, tg, src, c, r):
        out.append((label, tg, src, c, r))

    def nop(s):
        return None

    H = set(s0.hand)
    D = {k for k in DK if s0.deck[k] > 0}
    G = sorted(set(s0.gy))
    F = on(s0)
    opt = s0.opt
    X = set(s0.ex)
    kis = any(k in KIS for k in F)
    lil = any(k in LIL for k in F)
    rm = room(s0)
    if s0.pend:
        for p in sorted(set(s0.pend)):

            def c(s, p=p):
                s.pend.remove(p)
                s.opt.add(p)

            n = len(out)
            if p in ("KS1", "LS1"):
                src = "KS" if p == "KS1" else "LS"
                if len(F) == 1 and live_mon(s0, src):
                    for k in ("LS", "SW", "LT", "KL") if p == "KS1" else ("KS", "KF", "KL"):
                        if k in D:

                            def r(s, k=k):
                                s.deck[k] -= 1
                                ss(s, k, "deck")

                            E(f"{N[src]}① ({N[k]}をデッキから)", "am", src, c, r)
                        if k in H:

                            def r(s, k=k):
                                s.hand.remove(k)
                                ss(s, k, "hand")

                            E(f"{N[src]}① ({N[k]}を手札から)", "am", src, c, r)
            elif p == "EK1":
                if lil and live_mon(s0, "EK"):
                    E("Evilキスキル① (1枚ドロー)", "am", "EK", c, lambda s: s.hand.append("DR"))
            elif p == "EL1":
                if kis and live_mon(s0, "EL") and "YM" in s0.gy and "YM2" not in opt:
                    for _i, m in enumerate(s0.mons):
                        for e in sorted(set(m[2])):

                            def r(s, mk=m[0], e=e):
                                for m in s.mons:
                                    if m[0] == mk and e in m[2]:
                                        m[2].remove(e)
                                        s.gy.append(e)
                                        s.pend.append("YM2")
                                        return

                            E(f"Evilリィラ① (装備の{N[e]}を破壊)", "m", "EL", c, r)
                    for k in sorted(set(F)):

                        def r(s, k=k):
                            if leavek(s, k):
                                s.pend.append("YM2")

                        E(f"Evilリィラ① ({N[k]}を破壊)", "m", "EL", c, r)
                out.append(("", None, None, c, None))
            elif p == "LL1":
                if live_mon(s0, "LL"):

                    def r(s):
                        for k in ("LG", "CH", "EG"):
                            if not stroom(s):
                                break
                            if k in s.gy:
                                s.gy.remove(k)
                                s.st.append(k)
                            elif s.deck[k] > 0:
                                s.deck[k] -= 1
                                s.st.append(k)

                    E("リリートゥ① (罠をまとめてセット)", "m", "LL", c, r)
            elif p == "CR1":
                if live_mon(s0, "CR"):
                    for k in ("DS", "TR", "KY"):
                        if k in D:

                            def r(s, k=k):
                                s.deck[k] -= 1
                                s.gy.append(k)

                            E(f"紅涙① ({N[k]}を墓地へ)", "am", "CR", c, r)
            elif p == "ML2":
                for w in ("deck", "gy"):
                    if (w == "deck" and "PP" in D) or (
                        w == "gy" and "PP" in s0.gy and "PP" not in D
                    ):

                        def r(s, w=w):
                            if w == "deck":
                                s.deck["PP"] -= 1
                            else:
                                s.gy.remove("PP")
                            s.hand.append("PP")

                        E("マジカルーナ② (パスフレーズ)", "am", "ML", c, r)
            elif p == "GR1":
                out.append(("", None, None, c, None))
                if live_mon(s0, "GR") and stroom(s0):
                    for d in sorted(H):
                        if d != "DR" and "DR" in H:
                            continue

                        def cc(s, d=d, c=c):
                            c(s)
                            s.hand.remove(d)
                            s.gy.append(d) if d != "DR" else None

                        for k in G:
                            if k in ("LG", "CH"):

                                def r(s, k=k):
                                    s.gy.remove(k)
                                    s.st.append(k)

                                E(f"グリフォン① ({N[k]}をセット)", "m", "GR", cc, r)
            elif p == "LC1":
                for k in sorted(set(s0.gy) | set(s0.ban)):
                    if k in LF and k != "LC" and live_mon(s0, "LC"):
                        z = "gy" if k in s0.gy else "ban"
                        if rm:

                            def r(s, k=k, z=z):
                                getattr(s, z).remove(k)
                                ss(s, k, z)

                            if not (k == "RQ" and "RQss" in opt):
                                E(f"ラクリモーサ① ({N[k]}を特殊召喚)", "mw", "LC", c, r)
                        if k in ("DS", "LU"):

                            def r(s, k=k, z=z):
                                getattr(s, z).remove(k)
                                s.hand.append(k)

                            E(f"ラクリモーサ① ({N[k]}を手札に)", "mw", "LC", c, r)
            elif p == "LX1":
                out.append(("", None, None, c, None))
                if live_mon(s0, "LX"):
                    for d in sorted(H):
                        if d not in ("DR", "LU") and "DR" in H:
                            continue

                        def cc(s, d=d, c=c):
                            c(s)
                            s.hand.remove(d)
                            if d != "DR":
                                s.gy.append(d)
                            if d == "LU":
                                s.pend.append("LU1")

                        for k in ("DS", "CR", "LU"):
                            if k in D:

                                def r(s, k=k):
                                    s.deck[k] -= 1
                                    s.gy.append(k)

                                E(
                                    f"レクストレメンデ① (手札1枚を捨て、{N[k]}を墓地へ)",
                                    "am",
                                    "LX",
                                    cc,
                                    r,
                                )
            elif p == "LX3":
                for k in sorted({x for x in set(s0.gy) | set(s0.ban) if b(x) in DSM and x != "LX"}):
                    z = "gy" if k in s0.gy else "ban"

                    def r(s, k=k, z=z):
                        getattr(s, z).remove(k)
                        hand_or_ex(s, b(k))

                    E(f"レクストレメンデ③ ({N[b(k)]}を回収)", "w", None, c, r)
            elif p == "LU1":

                def c2(s):
                    s.pend.remove("LU1")

                if "LU" in s0.gy and rm:
                    E(
                        "ルリー① (自身を特殊召喚)",
                        "w",
                        None,
                        c2,
                        lambda s: (s.gy.remove("LU"), ss(s, "LU", "gy")),
                    )
            elif p == "YM2":
                out.append(("", None, None, c, None))
                if "YM" in s0.gy and rm:

                    def cc(s, c=c):
                        c(s)
                        s.gy.remove("YM")
                        s.ban.append("YM")

                    for k in sorted(
                        {
                            x
                            for x in s0.gy
                            if x in FIEND and x != "YM" and not (x == "RQ" and "RQss" in opt)
                        }
                    ):

                        def r(s, k=k):
                            s.gy.remove(k)
                            ss(s, k, "gy")

                        E(f"ヤマ② ({N[k]}を特殊召喚)", "w", None, cc, r)
            if len(out) == n:
                out.append(("", None, None, (lambda s, p=p: s.pend.remove(p)), None))
        return out
    # ---- open state
    if rm:
        if not s0.ns:
            for k in ("KS", "LS", "KF", "LT", "SW", "ML", "CR", "LU"):
                if k in H:

                    def r(s, k=k):
                        s.hand.remove(k)
                        s.ns = True
                        ss(s, k, "ns")

                    E(f"{N[k]}を通常召喚", "S", None, nop, r)
        for k, cnd in (("KF", lil), ("LT", kis)):
            if k in H and cnd and k + "ss" not in opt:

                def r(s, k=k):
                    s.hand.remove(k)
                    s.opt.add(k + "ss")
                    ss(s, k, "hand")

                E(f"{N[k]}を手札から特殊召喚", "S", None, nop, r)
        if "SW" in s0.gy and kis and "SW2" not in opt:
            E(
                "スウィート② (墓地から特殊召喚)",
                "w",
                None,
                lambda s: s.opt.add("SW2"),
                lambda s: (s.gy.remove("SW"), ss(s, "SW", "gy", fl="s")),
            )
        if live_mon(s0, "EK") and not lil and "EK2" not in opt:
            for k in G:
                if k in LIL:
                    E(
                        f"Evilキスキル② ({N[k]}を蘇生)",
                        "mw",
                        "EK",
                        lambda s: s.opt.add("EK2"),
                        lambda s, k=k: (s.gy.remove(k), ss(s, k, "gy"), lockF(s)),
                    )
        if live_mon(s0, "EL") and not kis and "EL2" not in opt:
            for k in G:
                if k in KIS:
                    E(
                        f"Evilリィラ② ({N[k]}を蘇生)",
                        "mw",
                        "EL",
                        lambda s: s.opt.add("EL2"),
                        lambda s, k=k: (s.gy.remove(k), ss(s, k, "gy"), lockF(s)),
                    )
        if live_mon(s0, "TT") and "TT2" not in opt:
            for k in G:
                if k in KIS or k in LIL:

                    def r(s, k=k):
                        s.gy.remove(k)
                        ss(s, k, "gy")
                        s.lock = "T"

                    E(f"テッキー② ({N[k]}を蘇生)", "mw", "TT", lambda s: s.opt.add("TT2"), r)
    if live_mon(s0, "SN") and "SN1" not in opt:
        ks = [k for k in G if k in KIS]
        ls = [k for k in G if k in LIL]

        def c(s):
            s.opt.add("SN1")
            leavek(s, "SN")

        done = set()
        for a in ks or [None]:
            for d in ls or [None]:
                if a is None and d is None:
                    continue
                if a == d and s0.gy.count(a) < 2:
                    d = None
                sg = tuple(sorted(x for x in (a, d) if x))
                if sg in done:
                    continue
                done.add(sg)

                def r(s, sg=sg):
                    for k in sg:
                        if room(s):
                            s.gy.remove(k)
                            ss(s, k, "gy")

                E(f"サニー① ({'・'.join(N[x] for x in sg)}を蘇生)", "mw", "SN", c, r)
    if live_mon(s0, "AB") and "AB1" not in opt and H:
        for d in sorted(H):
            if d not in ("DR", "LU") and ("DR" in H):
                continue

            def c(s, d=d):
                s.opt.add("AB1")
                s.hand.remove(d)
                if d != "DR":
                    s.gy.append(d)
                if d == "LU":
                    s.pend.append("LU1")

            for k in G:
                if k in LD:

                    def r(s, k=k):
                        if k == "RQ" and "RQss" in s.opt:
                            return
                        leavek(s, "AB", "none")
                        s.opt.add("ABret")
                        s.gy.remove(k)
                        ss(s, k, "gy")

                    E(f"{N['AB']}① (手札1枚を捨て、自身を除外して{N[k]}を蘇生)", "mw", "AB", c, r)
    if live_mon(s0, "KD") and "KD1" not in opt:
        for k, z in (
            ("SW", "deck"),
            ("LS", "deck"),
            ("LT", "deck"),
            ("KL", "deck"),
            ("LJ", "ex"),
            ("EL", "ex"),
        ):
            if (z == "deck" and k in D) or (z == "ex" and s0.ex.count(k) > (0 if k == "LJ" else 1)):

                def c(s, k=k, z=z):
                    s.opt.add("KD1")
                    if z == "deck":
                        s.deck[k] -= 1
                        s.gy.append(k)
                    else:
                        s.ex.remove(k)
                        s.gy.append(k + "~")

                E(f"ディール① ({N[k]}を墓地へ)", "m", "KD", c, lambda s: s.opt.add("KDdraw"))
    if live_mon(s0, "LJ") and "LJ1" not in opt:
        for k in ("KS", "KF", "KL"):
            if k in D:

                def c(s, k=k):
                    s.opt.add("LJ1")
                    s.deck[k] -= 1
                    s.gy.append(k)

                E(f"ジェイル① ({N[k]}を墓地へ)", "m", "LJ", c, nop)
    if live_mon(s0, "RQ"):
        for k in ("CR", "DS"):
            for z in ("deck", "hand"):
                if k in (D if z == "deck" else H):

                    def r(s, k=k, z=z):
                        if z == "deck":
                            s.deck[k] -= 1
                        else:
                            s.hand.remove(k)
                        ss(s, k, z)

                    E(
                        f"鎮魂棺① ({N[k]}を特殊召喚)",
                        "am" if z == "deck" else "m",
                        None,
                        lambda s: leavek(s, "RQ"),
                        r,
                    )
    for q in ("RQ", "SQ"):
        if q + "2" not in opt and stroom(s0):
            for z in ("field", "gy"):
                if (z == "field" and live_mon(s0, q)) or (z == "gy" and q in s0.gy):
                    for k in sorted({m[0] for m in s0.mons if m[0] in LF and m[0] not in LINK}):

                        def r(s, q=q, z=z, k=k):
                            if z == "gy":
                                s.gy.remove(q)
                            else:
                                leavek(s, q, "none")
                            for m in s.mons:
                                if m[0] == k:
                                    m[2].append(q)
                                    return

                        E(
                            f"{N[q]}② ({N[k]}に装備)",
                            "w" if z == "gy" else "m",
                            None,
                            lambda s, q=q: s.opt.add(q + "2"),
                            r,
                        )
    if live_mon(s0, "SQ") and "SQ1" not in opt:
        for tg in ("LC", "LX", "DI"):
            if tg in X and can_ex(s0, tg):
                pool = [k for k in s0.gy if b(k) in MONS]
                for c in fus_sets(pool, tg):
                    mats = [pool[i] for i in c]

                    def r(s, mats=mats, tg=tg):
                        for k in mats:
                            s.gy.remove(k)
                            back(s, k)
                        s.ex.remove(tg)
                        ss(s, tg, "ex", how="F")

                    E(
                        f"大聖棺① (墓地の{'・'.join(N[b(k)] for k in mats)}を戻し"
                        f"{N[tg]}を融合召喚)",
                        "mw",
                        "SQ",
                        lambda s: s.opt.add("SQ1"),
                        r,
                    )
    if "DS" in H and "DS1" not in opt:
        for k in ("TR", "KY"):
            if k in D:

                def r(s, k=k):
                    s.deck[k] -= 1
                    s.hand.append(k)

                E(
                    f"デモンスミス① ({N[k]}をサーチ)",
                    "a",
                    None,
                    lambda s: (s.opt.add("DS1"), s.hand.remove("DS"), s.gy.append("DS")),
                    r,
                )
    if live_mon(s0, "DS") and "DS2" not in opt:
        for m in s0.mons:
            for e in sorted(set(m[2])):
                for k in sorted({x for x in F if x in ("LX", "DI", "YM", "CR", "LU", "KD")}):

                    def r(s, e=e, k=k):
                        for m in s.mons:
                            if e in m[2]:
                                m[2].remove(e)
                                s.gy.append(e)
                                break
                        leavek(s, k)

                    E(
                        f"デモンスミス② (装備の{N[e]}と{N[k]}を墓地へ)",
                        "m",
                        "DS",
                        lambda s: s.opt.add("DS2"),
                        r,
                    )
    if "DS" in s0.gy and "DS3" not in opt and rm:
        for k in G:
            if k != "DS" and b(k) in LF:
                E(
                    f"デモンスミス③ ({N[b(k)]}を戻し自身を特殊召喚)",
                    "w",
                    None,
                    lambda s, k=k: (s.opt.add("DS3"), s.gy.remove(k), back(s, k)),
                    lambda s: "DS" in s.gy and (s.gy.remove("DS"), ss(s, "DS", "gy")),
                )
    if "TR" in H and "TR1" not in opt:
        for k in ("LU", "CR", "DS"):
            if k in D:
                for d in sorted(set(s0.hand) - {"TR"} | {k}):
                    if d not in ("DR", "LU", "DS", k):
                        continue

                    def r(s, k=k, d=d):
                        s.deck[k] -= 1
                        s.hand.append(k)
                        s.hand.remove(d)
                        if d != "DR":
                            s.gy.append(d)
                        if d == "LU":
                            s.pend.append("LU1")

                    E(
                        f"詠聖① ({N[k]}を加え、{N[d]}を捨てる)",
                        "a",
                        None,
                        lambda s: (s.opt.add("TR1"), s.hand.remove("TR"), s.gy.append("TR")),
                        r,
                    )
    for sp in ("TR", "KY"):
        if sp in s0.gy and sp + "2" not in opt:
            pool = [(m[0], i, None) for i, m in enumerate(s0.mons) if m[0] != "NB"]
            if sp == "KY":
                pool += [(e, i, e) for i, m in enumerate(s0.mons) if b(m[0]) in DSM for e in m[2]]
            else:
                pool += [(k, None, "hand") for k in s0.hand if k in MONS]
            ks = [p[0] for p in pool]
            for tg in ("LC", "LX", "DI"):
                if tg in X and can_ex(s0, tg):
                    for c in fus_sets(ks, tg):
                        mats = [pool[i] for i in c]

                        def r(s, mats=mats, tg=tg):
                            for k, _i, e in mats:
                                if e == "hand":
                                    s.hand.remove(k)
                                    s.gy.append(k)
                                elif e:
                                    for m in s.mons:
                                        if e in m[2]:
                                            m[2].remove(e)
                                            s.gy.append(e)
                                            break
                            for k, _i, e in mats:
                                if e is None:
                                    leavek(s, k)
                            s.ex.remove(tg)
                            ss(s, tg, "ex", how="F")

                        E(
                            f"{N[sp]}② ({'・'.join(N[m[0]] for m in mats)}で{N[tg]}を融合召喚)",
                            "w",
                            None,
                            lambda s, sp=sp: (
                                s.opt.add(sp + "2"),
                                s.gy.remove(sp),
                                s.ban.append(sp),
                            ),
                            r,
                        )
    if "PP" in H and "PPa" not in opt:
        for k in ("TS", "EN", "LG", "CH") + (("EKL",) if kis and lil else ()):
            if k in D:

                def r(s, k=k):
                    s.deck[k] -= 1
                    s.hand.append(k)

                E(
                    f"パスフレーズ ({N[k]}をサーチ)",
                    "a",
                    None,
                    lambda s: (s.opt.add("PPa"), s.hand.remove("PP"), s.gy.append("PP")),
                    r,
                )
    if "TS" in H and "TSa" not in opt and stroom(s0):
        for k in ("KS", "LS", "KF", "LT", "SW", "ML", "KL"):
            if k in D:

                def r(s, k=k):
                    s.deck[k] -= 1
                    s.hand.append(k)

                E(
                    f"トラブルサン ({N[k]}をサーチ)",
                    "a",
                    None,
                    lambda s: (s.opt.add("TSa"), s.hand.remove("TS"), s.st.append("TS")),
                    r,
                )
    if "EN" in H and "ENa" not in opt and len(s0.hand) > 1 and rm:
        for d in sorted(set(s0.hand) - {"EN"} or {"DR"}):
            if d != "DR" and "DR" in H:
                continue
            for k in ("KS", "LS", "KL", "KF", "SW"):
                if k in D:

                    def c(s, d=d):
                        s.opt.add("ENa")
                        s.hand.remove("EN")
                        s.gy.append("EN")
                        s.hand.remove(d)
                        if d != "DR":
                            s.gy.append(d)

                    def r(s, k=k):
                        s.deck[k] -= 1
                        ss(s, k, "deck")
                        s.lock = "T"

                    E(f"エントランス ({N[k]}を特殊召喚)", "a", None, c, r)
    for k in ("LG", "CH"):
        if k in H and stroom(s0):
            E(f"{N[k]}をセット", "S", None, nop, lambda s, k=k: (s.hand.remove(k), s.st.append(k)))
    if "KL" in H and "KL1" not in opt and rm:
        for k in sorted({x for x in set(s0.gy) | set(s0.ban) if b(x) in KIS | LIL}):
            z = "gy" if k in s0.gy else "ban"

            def r(s, k=k, z=z):
                getattr(s, z).remove(k)
                back(s, k)
                s.hand.remove("KL")
                ss(s, "KL", "hand")

            E(
                f"Lv8ライブツイン① ({N[b(k)]}を戻し自身を特殊召喚)",
                "w",
                None,
                lambda s: s.opt.add("KL1"),
                r,
            )
    if live_mon(s0, "KL") and "KL2" not in opt:
        for sp in ("TS", "EN", "PP"):
            if sp in s0.gy:
                for k in G:
                    if k in EVILM:

                        def c(s, sp=sp):
                            s.opt.add("KL2")
                            s.gy.remove(sp)
                            s.ban.append(sp)
                            leavek(s, "KL")

                        E(
                            f"Lv8ライブツイン② ({N[k]}を蘇生)",
                            "mw",
                            None,
                            c,
                            lambda s, k=k: (s.gy.remove(k), ss(s, k, "gy")),
                        )
                break
    return out


def lockF(s):
    if s.lock != "T":
        s.lock = "F"


MATS = dict(
    KD=(1, 1, lambda c: c[0] in KIS),
    LJ=(1, 1, lambda c: c[0] in LIL),
    RQ=(1, 1, lambda c: c[0] in LF),
    EK=(2, 2, lambda c: any(k in KIS for k in c)),
    EL=(2, 2, lambda c: any(k in LIL for k in c)),
    TT=(2, 2, lambda c: any(k in LIVEM | EVILM for k in c)),
    SQ=(2, 2, lambda c: any(k in LF for k in c)),
    YM=(2, 2, lambda c: all(k in FIEND for k in c)),
    AG=(2, 3, lambda c: any(k in LF for k in c)),
    SN=(2, 4, lambda c: any(k in EVILM for k in c)),
    LL=(2, 4, lambda c: any(k in KIS | LIL for k in c)),
    GR=(2, 4, lambda c: len(set(c)) == len(c)),
    AB=(2, 4, lambda c: any(k in FIEND for k in c)),
)


def exsum(t):
    s0 = thaw(t)
    out = []
    n = len(s0.mons)
    for tg in sorted(set(s0.ex)):
        if not can_ex(s0, tg):
            continue
        if tg in XYZ:
            pool = DARK2 if tg == "JB" else LV6F
            idx = [i for i, m in enumerate(s0.mons) if m[0] in pool]
            seen = set()
            for c in itertools.combinations(idx, 2):
                sg = tuple(sorted(s0.mons[i][0] for i in c))
                if sg in seen:
                    continue
                seen.add(sg)

                def r(s, c=c, tg=tg):
                    for i in sorted(c, reverse=True):
                        for e in s.mons[i][2]:
                            s.gy.append(e)
                        s.mons.pop(i)
                    s.ex.remove(tg)
                    ss(s, tg, "ex")

                out.append(
                    (
                        f"{N[tg]}をX召喚 ({'・'.join(N[x] for x in sg)})",
                        "S",
                        None,
                        lambda s: None,
                        r,
                    )
                )
            continue
        if tg not in MATS:
            continue
        lo, hi, ok = MATS[tg]
        L = LINK[tg]
        seen = set()
        for r_ in range(lo, min(hi, n) + 1):
            for c in itertools.combinations(range(n), r_):
                names = [s0.mons[i][0] for i in c]
                if not ok(names):
                    continue
                sums = {0}
                for k in names:
                    sums = {x + y for x in sums for y in ({1, LINK[k]} if k in LINK else {1})}
                if L not in sums:
                    continue
                rest = [m for j, m in enumerate(s0.mons) if j not in c]
                places = []
                if not any(m[1] for m in rest):
                    places.append(True)
                if sum(1 for m in rest if not m[1]) < 5 and any(
                    (m[0] in DOWN if m[1] else m[0] in SIDE) for m in rest
                ):
                    places.append(False)
                for emz in places:
                    sg = (
                        tuple(
                            sorted((s0.mons[i][0], s0.mons[i][1], tuple(s0.mons[i][2])) for i in c)
                        ),
                        emz,
                    )
                    if sg in seen:
                        continue
                    seen.add(sg)

                    def r(s, c=c, tg=tg, emz=emz):
                        for i in sorted(c, reverse=True):
                            leave(s, i)
                        s.ex.remove(tg)
                        if tg in ("KD", "LJ"):
                            s.opt.add(tg + "ls")
                        if tg == "RQ":
                            s.opt.add("RQss")
                        ss(s, tg, "ex", emz=emz, how="L")

                    out.append(
                        (
                            f"{N[tg]}をL召喚 ({'・'.join(N[x] for x in sorted(names))}"
                            f"{'、EX' if emz else ''})",
                            "S",
                            None,
                            lambda s: None,
                            r,
                        )
                    )
    return out


def successors(t, neg=False):
    """Next states: [(state, label)].

    With ``neg`` each item is (state, label, tags, src, negated), where negated holds the state
    after the effect was negated and the state after the monster itself was negated (or None).
    """
    effs = effects(t)
    if not t[9]:
        effs = effs + exsum(t)
    out = []
    for label, tg, src, c, r in effs:
        s = thaw(t)
        c(s)
        if tg is None:
            out.append((s.freeze(), "") if not neg else (s.freeze(), "", None, None, None))
            continue
        if neg:
            q = thaw(t)
            c(q)
            if src and (src in KIS or src in LIL) and "KDdraw" in t[8]:
                q.hand.append("DR")
            q2 = None
            if "m" in tg and src:
                q2 = thaw(q.freeze())
                for m in q2.mons:
                    if m[0] == src and "n" not in m[3]:
                        m[3] += "n"
                        break
                q2 = q2.freeze()
            negs = (q.freeze(), q2)
        if tg != "S" and "ML1" not in s.opt and ("ML" in s.hand or "ML" in s.gy) and not neg:
            for k in sorted({m[0] for m in s.mons if m[0] in ML_SRC}):
                z = thaw(s.freeze())
                z.opt.add("ML1")
                leavek(z, k)
                w = "hand" if "ML" in z.hand else "gy"
                getattr(z, w).remove("ML")
                ss(z, "ML", w, fl="b" if w == "gy" else "")
                try:
                    r(z)
                except ValueError:
                    continue
                out.append((z.freeze(), f"{label} ←チェーンしてマジカルーナ① ({N[k]}をリリース)"))
        r(s)
        out.append((s.freeze(), label) if not neg else (s.freeze(), label, tg, src, negs))
    return out


# ---- opponent's turn: the best sum of interruptions is found by a small search over the Evil Twin
# cards; the other cards simply add up.


def pick(cards, names, first):
    """Revival targets worth trying: those in ``first``, plus one of the others."""
    c = sorted(
        {x for x in cards if x in names}, key=lambda k: (first.index(k) if k in first else 9, k)
    )
    out = [k for k in c if k in first]
    rest = [k for k in c if k not in first][:1]
    return out + rest


def rem(items, k):
    out = list(items)
    out.remove(k)
    return out


@cache
def opp(field, gy, st, ex, used):
    """Best (value, uses) on the opponent's turn. The order of the uses is free.

    The lock of グリフォン also binds our own monsters unless they are linked; that is not modelled,
    so check in ocgsim that the zones work out.
    """
    best = (0.0, ())
    F = list(field)

    def nm(k):
        return k.rstrip("^")

    def gg(k):
        return k.replace("^", "~")

    kis = any(nm(k) in KIS for k in F)
    lil = any(nm(k) in LIL for k in F)
    B = [nm(k) for k in F]

    def go(f, g, s, x, u, v, p):
        nonlocal best
        r = opp(tuple(sorted(f)), tuple(sorted(g)), tuple(sorted(s)), tuple(sorted(x)), u)
        if v + r[0] > best[0]:
            best = (v + r[0], p + r[1])

    def arrive(f, ks, u):
        v = 0
        p = ()
        K = any(nm(k) in KIS for k in f)
        Li = any(nm(k) in LIL for k in f)
        ks = [nm(k) for k in ks]
        if "EK" in ks and Li and "EK1" not in u:
            v += DRAW
            p += ("Evilキスキル①のドロー",)
            u = u | {"EK1"}
        if "EL" in ks and K and "EL1" not in u:
            v += 1
            p += ("Evilリィラ①の破壊",)
            u = u | {"EL1"}
        if "TT" in ks and "TT1" not in u:
            v += 1
            p += ("テッキー①の無効",)
            u = u | {"TT1"}
        return v, p, u

    if "LG" in st and any(k in EVILM for k in B):
        v = 1 + (DRAW if kis else 0) + (1 if lil else 0)
        p = (
            ("レガシーの無効",)
            + (("レガシーのドロー",) if kis else ())
            + (("レガシーの破壊",) if lil else ())
        )
        go(F, (*gy, "LG"), rem(st, "LG"), ex, used | {"LG"}, v, p)
        if kis and lil:
            return best  # waiting gains nothing
    if "SN" in B and "SN1" not in used:
        sn = "SN" if "SN" in F else "SN^"
        for a in pick(gy, KIS, ["EK", "LL"]) or [None]:
            for d in pick(gy, LIL, ["EL", "LL"]) or [None]:
                if a == d:
                    continue
                new = [x for x in (a, d) if x]
                g = list(gy)
                for x in new:
                    g.remove(x)
                f = rem(F, sn) + new
                v, p, u = arrive(f, new, used | {"SN1"})
                go(
                    f,
                    (*g, gg(sn)),
                    st,
                    ex,
                    u,
                    v,
                    (f"[サニー①: {'・'.join(N[x] for x in new)}]", *p),
                )
    for me, tgt, cond, o, fi in (
        ("EK", LIL, not lil, "EK2", ["EL", "LL"]),
        ("EL", KIS, not kis, "EL2", ["EK", "LL"]),
    ):
        if me in B and cond and o not in used:
            for k in pick(gy, tgt, fi):
                f = [*F, k]
                v, p, u = arrive(f, [k], used | {o})
                go(f, rem(gy, k), st, ex, u, v, (f"[{N[me]}②: {N[k]}]", *p))
    if "LL" in F and "LL2" not in used:
        cost = [k for k in gy if b(k) in EVILM or k in EVILT]
        if cost:
            cost = sorted(
                cost,
                key=lambda k: [
                    k.endswith("~"),
                    k in EVILT,
                    k in ("KD", "LJ", "TT", "SN"),
                    True,
                ].index(True),
            )[0]  # banish the card that is worth least in the graveyard
            for k in sorted(set(ex)):
                f = [*rem(F, "LL"), k + "^"]
                v, p, u = arrive(f, [k], used | {"LL2"})
                go(
                    f,
                    [*rem(gy, cost), "LL"],
                    st,
                    rem(ex, k),
                    u,
                    v,
                    (f"[リリートゥ②: {N[b(cost)]}を除外し{N[k]}]", *p),
                )
    if "CH" in st:
        for k in pick(gy, KIS, ["EK", "LL"]) + [
            x for x in pick(gy, LIL, ["EL", "LL"]) if x != "LL"
        ]:
            f = [*F, k]
            g = [*rem(gy, k), "CH"]
            st2 = rem(st, "CH")
            v, p, u = arrive(f, [k], used)
            go(f, g, st2, ex, u, v, (f"[チャレンジ: {N[k]}]", *p))
            if "TT" in ex:
                cs = sorted(
                    {
                        tuple(sorted(c))
                        for c in itertools.combinations(f, 2)
                        if any(nm(y) in LIVEM | EVILM for y in c)
                        and not any(nm(y) in ("GR", "LL", "AB", "SN") for y in c)
                    }
                )
                for c in cs:
                    f2 = list(f)
                    g2 = list(g)
                    for y in c:
                        f2.remove(y)
                        g2.append(gg(y))
                    f2.append("TT")
                    v, p, u = arrive(f2, ["TT"], used)
                    go(
                        f2,
                        g2,
                        st2,
                        rem(ex, "TT"),
                        u,
                        v,
                        (
                            f"[チャレンジ: {N[k]}を蘇生し"
                            f"{'・'.join(N[nm(y)] for y in c)}でテッキー]",
                            *p,
                        ),
                    )
    return best


TW = KIS | LIL | EVILM


def evaluate(t):
    """(value, parts) of the interruptions that ``t`` leaves for the opponent's turn."""
    f = [m[0] for m in t[5]]
    if "ABret" in t[8]:
        f.append("AB")
    gy = t[2]
    v = 0.0
    p = ()
    di = any(m[0] == "DI" and any(e in ("RQ", "SQ", "AG") for e in m[2]) for m in t[5])
    if di or ("DI" in gy and ("AG" in f or ("AG" in gy and "CR" in gy))):
        v += 1
        p += ("ディエスイレ①の無効",)
    if "CS" in f:
        v += W_CAESAR
        p += ("シーザー①の無効",)
    if "JB" in f:
        v += 1
        p += ("ジャッジ・バスター①の無効",)
    if "AB" in f and t[0]:
        v += 1
        p += (f"{N['AB']}①の破壊",)
    if "KL" in f and any(k in gy for k in ("TS", "EN", "PP")) and (t[1][EI] > 0 or "EKL" in t[0]):
        v += 1
        p += ("Lv8ライブツイン②→Lv8イビルツイン①",)

    def cap(codes):
        c = sorted(codes)
        return [k for i, k in enumerate(c) if k not in c[:i] or k in ("EK", "EL")]

    tw = tuple(sorted(k for k in f if k in TW))
    if tw or "CH" in t[6]:  # a set チャレンジ works from an empty field too
        r = opp(
            tw,
            tuple(cap([k for k in gy if b(k) in TW or k in EVILT])),
            tuple(sorted({k for k in t[6] if k in ("LG", "CH")})),
            tuple(sorted(k for k in set(t[4]) if k in ("SN", "TT", "EL", "EK"))),
            frozenset(),
        )
        v += r[0]
        p += r[1]
    lock = "GR" in f
    return v + (W_LOCK if lock else 0), (("グリフォンの封殺",) if lock else ()) + p


EI = DK.index("EKL")


# ---- interface used by search.py
DEFAULT_BUILD = "デモンスミス型"
TRAPS = ("うらら", "泡影/ヴェーラー", "わらし")


def configure(lock=None, count=None, caesar=None):
    """Set the value of the lock and which draws of the opponent keep states apart."""
    global W_LOCK, COUNT, W_CAESAR
    if lock is not None:
        W_LOCK = lock
    if caesar is not None:
        W_CAESAR = caesar
    if count is not None:
        COUNT = count


def key(t):
    return hash(t[:12])


def pending(t):
    """True while a trigger is waiting, i.e. the state is not a place to stop."""
    return bool(t[9])


def counters(t):
    """(draws by フワロス, draws by 増殖するG, number of summons)."""
    return t[12]


def potential(t, v):
    """Order of the beam: the value of the board plus what can still be used this turn."""
    gy, opt = t[2], t[8]
    field = [m[0] for m in t[5]]
    p = 10 * v + 2 * len(field) + 0.8 * sum(LINK.get(k, 0) for k in field) + 0.4 * len(t[0])
    p += sum(len(m[2]) for m in t[5]) * 0.5
    for k, used, w in (
        ("CR", "", 1.5),
        ("YM", "YM2", 1.5),
        ("DS", "DS3", 2),
        ("KY", "KY2", 1.5),
        ("TR", "TR2", 1.5),
    ):
        if k in gy and used not in opt:
            p += w
    p += sum(1 for k in ("EK", "EL") if k in gy or k in field)
    p += 0.3 * (30 - len(opt))
    return p + (4 if t[9] else 0)


def negated(t, label):
    """{hand trap: state} after the opponent stops the effect ``label`` activated in ``t``."""
    base = label.split(" ←")[0]
    out = {}
    for _, lb, tg, _, q in successors(t, neg=True):
        if lb != base or not tg or tg == "S":
            continue
        if "a" in tg:
            out["うらら"] = q[0]
        if "m" in tg and q[1]:
            out["泡影/ヴェーラー"] = q[1]
        if "w" in tg:
            out["わらし"] = q[0]
    return out


def nibiru(t):
    """State after 原始生命態ニビル, or None if it cannot be summoned here."""
    s = thaw(t)
    if not s.mons or s.nsum < 5 or s.pend:
        return None
    for i in range(len(s.mons) - 1, -1, -1):
        leave(s, i)
    s.mons.append(["NB", False, [], ""])
    return s.freeze()


def describe(t):
    ab = "(+ア＝バオ)" if "ABret" in t[8] else ""  # noqa: RUF001
    return (
        f"場 {'・'.join(N[m[0]] for m in t[5]) or 'なし'}{ab}"
        f" / 伏せ {'・'.join(N[k] for k in t[6]) or 'なし'} / 手札 {len(t[0])}枚"
    )
