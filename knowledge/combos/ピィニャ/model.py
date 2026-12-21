"""Simplified model of the ピィニャ deck: own turn 1 going first, plus the interruptions left.

The texts are the OCR of the card images of the new theme (PASO-JP014-017, 031, 039, 040, 056, 057,
075), given by the operator on 2026-12-21; the official database does not have them yet. Points that
the text leaves open are read as noted in ``README.md`` ("前提と限界").

It is written for speed, so it is not a rules engine:

- Zones are counted, not placed: five main monster zones and one Extra Monster Zone (Fusion, Synchro
  and Xyz monsters may also use the main zones), five spell/trap zones that include the two
  Pendulum Zones. Battle positions and ATK are not tracked.
- A card is a short code (see ``N``). ``DR`` is any other card in the hand.
- ``TK`` is a 幸せの欠片トークン on our field; ``ot`` counts those on the opponent's field (we
  put them there; the opponent starts with an empty field).
- Flags of a monster: ``b`` = banished when it leaves the field (プニコール①), ``e`` = returns
  to the hand in the End Phase (幻惑の綺羅星①), ``n`` = its effects are negated this turn,
  ``1`` = ① of this プププニコール is used.
- The forced "when targeted" effects (ペロロ③, ラパパン③, ポッポム②, プニコール②) resolve as chain
  link 2 on top of the effect that targets the monster. A hand trap that answers "when ... is
  activated" (灰流うらら, 屋敷わらし) can only answer the last link, so the targeting effect is
  out of its reach (rulings.md); 泡影 / ヴェーラー still reach it.
- An Extra Deck Pendulum monster that went to the Extra Deck face up has a trailing ``+``. Pendulum
  Summons from the Extra Deck are not modelled (whether a never-summoned Fusion/Synchro Pendulum
  monster may be Pendulum Summoned from there is not checked).

``search.py`` in the parent directory drives the functions listed under "interface" at the bottom.
"""

from __future__ import annotations

import itertools
from collections import Counter

N = dict(
    PU="プニコール",
    PE="ペロロ",
    RA="ラパパン",
    PO="ポッポム",
    PL="プラネット",
    CI="サークル",
    DV="ダイブ",
    KR="綺羅星",
    MN="見習い魔術師",
    DR="その他の手札",
    PT="パーティー",
    PR="パレード",
    PX="プププニコール",
    AI="アイトワラス",
    FB="フォボスコボス",
    TK="欠片トークン",
    NB="ニビルトークン",
)
ATTR = dict(PU="地", PE="水", RA="炎", PO="風", PT="闇", PR="闇", PX="光")
PIN = {"PU", "PE", "RA", "PO", "PT", "PR", "PX"}  # ピィニャ monsters
PINMAIN = ("PU", "PE", "RA", "PO")
PINCARDS = ("PU", "PE", "RA", "PO", "PL", "CI", "DV")  # ピィニャ cards of the Main Deck
TRIG = {"PE", "RA", "PO", "PU"}  # monsters with a "when targeted" effect
EXK = {"PT", "PR", "PX", "AI", "FB"}
PMON = ("PT", "PR")  # ピィニャ Pendulum monsters (Extra Deck)
L4 = {"PE", "RA", "PO", "KR"}
L8 = {"PU", "PT", "PR"}
PSUM = {"PU", "PE", "RA", "PO", "KR", "MN"}  # levels 1-8 in the hand (scales 0 and 9)
ILLUSION_SEARCH = ("PU", "PE", "RA", "PO", "KR")  # 見習い魔術師② (幻想魔族, not itself)
KR_SS = ("PE", "RA", "PO", "MN")  # 綺羅星① (level 7 or lower 幻想魔族, not itself)
BUILDS = {
    "純構築": {
        "PU": 3,
        "PE": 3,
        "RA": 3,
        "PO": 2,
        "PL": 3,
        "CI": 2,
        "DV": 2,
        "KR": 0,
        "MN": 0,
    },
    "幻惑型": {
        "PU": 2,
        "PE": 3,
        "RA": 3,
        "PO": 2,
        "PL": 3,
        "CI": 2,
        "DV": 2,
        "KR": 2,
        "MN": 1,
    },
}
DK = tuple(BUILDS["純構築"])
EXTRA = dict(PT=2, PR=2, PX=2, AI=1, FB=1)
DEFAULT_BUILD = "純構築"
TRAPS = ("うらら", "泡影/ヴェーラー", "わらし")
W_LOCK = 0.0  # no lock in this deck; kept for search.py
W_PX = 1.0  # one use of プププニコール② (only monster effects; once per chain, no limit per turn)
DRAW = 0.5  # value of one draw (decided by the operator)
# プニコール② may place a face-down Pendulum monster of the Extra Deck (ruling by the operator,
# 2026-12-21). 0 = only face-up ones (those that went there from the field), for comparison.
FACEDOWN = 1
# Value of one token on the opponent's field. 0: the operator has not given it a weight; set it
# (``--weight fill=10``) only to steer the search toward filling the opponent's Main Monster Zones.
FILL = 0.0
COUNT = ""


class S:
    """Mutable state; ``freeze`` gives the hashable tuple that the search keeps.

    mons: [code, flags, materials]; st: set cards; pz: cards in the Pendulum Zones; fs: field spell;
    opt: used once-per-turn effects; lock: "I" = only 幻想魔族 may be Special Summoned (ポッポム①),
    "L" = tokens cannot be Link Material (ペロロ③), "N" = the opponent has 原始生命態ニビル;
    ot: tokens on the opponent's field; pend: triggers waiting to be activated.
    """

    __slots__ = (
        "ban",
        "deck",
        "ex",
        "fs",
        "fw",
        "g",
        "gy",
        "hand",
        "lock",
        "mons",
        "ns",
        "nsum",
        "opt",
        "ot",
        "pend",
        "pz",
        "st",
        "tmp",
    )

    def freeze(s):
        return (
            tuple(sorted(s.hand)),
            tuple(s.deck[k] for k in DK),
            tuple(sorted(s.gy)),
            tuple(sorted(s.ban)),
            tuple(sorted(s.ex)),
            tuple(sorted((m[0], m[1], tuple(sorted(m[2]))) for m in s.mons)),
            tuple(sorted(s.st)),
            tuple(sorted(s.pz)),
            s.fs,
            s.ns,
            tuple(sorted(s.opt)),
            "".join(sorted(set(s.lock))),
            s.ot,
            tuple(sorted(s.pend)),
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
    s.mons = [[m[0], m[1], list(m[2])] for m in t[5]]
    s.st = list(t[6])
    s.pz = list(t[7])
    s.fs = t[8]
    s.ns = t[9]
    s.opt = set(t[10])
    s.lock = t[11]
    s.ot = t[12]
    s.pend = list(t[13])
    s.fw, s.g, s.nsum = t[15]
    s.tmp = None
    return s


def initial(hand, build=DEFAULT_BUILD):
    """Start of own turn 1 with ``hand`` (codes)."""
    s = S()
    s.hand = list(hand)
    s.deck = dict(BUILDS[build])
    for k in s.hand:
        if k != "DR":
            s.deck[k] -= 1
    s.gy, s.ban, s.mons, s.st, s.pz, s.pend = [], [], [], [], [], []
    s.ex = [k for k, n in EXTRA.items() for _ in range(n)]
    s.fs, s.ns, s.opt, s.lock, s.ot = "", False, set(), "", 0
    s.fw = s.g = s.nsum = 0
    s.tmp = None
    return s.freeze()


# ---- zones and moves of cards


def nonex(s):
    return sum(1 for m in s.mons if m[0] not in EXK)


def used_main(s):
    e = len(s.mons) - nonex(s)
    return nonex(s) + max(0, e - 1)


def room_main(s):
    return used_main(s) < 5


def room_ex(s):
    return len(s.mons) == nonex(s) or used_main(s) < 5


def stroom(s):
    return len(s.st) + len(s.pz) < 5


def live(m):
    return "n" not in m[1]


def flag(m, f):
    m[1] = "".join(sorted(set(m[1]) | set(f)))


def lock(s, c):
    if c not in s.lock:
        s.lock += c


def summon(s, code, src, flags=""):
    """Put ``code`` on our field. src: ns / hand / gy / deck / ex / p (Pendulum Summon)."""
    m = [code, flags, []]
    s.mons.append(m)
    s.nsum += 1
    if src != "ns":
        s.g += 1
    if src in ("deck", "ex"):
        s.fw += 1
    if code == "KR" and "KR1" not in s.opt:
        s.pend.append("KR1")
    if code == "MN" and "MN2" not in s.opt:
        s.pend.append("MN2")
    return m


def token(s, mine=True):
    """Special Summon a 幸せの欠片トークン to our field (mine) or the opponent's."""
    if mine:
        if not room_main(s):
            return False
        s.mons.append(["TK", "", []])
    else:
        if s.ot >= 5:
            return False
        s.ot += 1
    s.g += 1
    s.nsum += 1
    return True


def leave(s, m, dest):
    """``m`` leaves the field to dest: gy / hand / ban / mat (becomes Xyz Material; returned)."""
    s.mons.remove(m)
    s.gy.extend(m[2])
    k = m[0]
    if k in ("TK", "NB"):
        return None
    if dest == "mat":
        return k
    if "b" in m[1]:
        s.ban.append(k)
    elif dest == "hand":
        (s.ex if k in EXK else s.hand).append(k)
    elif dest == "gy":
        if k in PMON:
            s.ex.append(k + "+")
        else:
            s.gy.append(k)
    else:
        s.ban.append(k)
    return None


def take_ex(s, k):
    """Remove a face-down ``k`` from the Extra Deck (to summon it)."""
    if k in s.ex:
        s.ex.remove(k)
        return True
    return False


def pmon_choices(s, n):
    """Choices of the Pendulum monster placed by each of ``n`` プニコール②."""
    avail = sorted(
        {k.rstrip("+") for k in s.ex if k.rstrip("+") in PMON and (FACEDOWN or "+" in k)}
    )
    if not avail:
        return [(None,) * n]
    return list(itertools.product(avail, repeat=n))


def fire(s, m, choice=None):
    """The forced effect of ``m`` when it is targeted (if it has one and is not negated)."""
    if not live(m):
        return
    k = m[0]
    if k == "PE":
        if token(s, True):
            lock(s, "L")
    elif k in ("RA", "PO"):
        token(s, False)
    elif k == "PU" and choice and len(s.pz) < 2 and stroom(s):
        for c in (choice + "+", choice) if FACEDOWN else (choice + "+",):
            if c in s.ex:
                s.ex.remove(c)
                s.pz.append(choice)
                break


def protected(ms):
    """A targeted monster puts its forced effect on top of the chain."""
    return any(m[0] in TRIG and live(m) for m in ms)


def search(s, k):
    s.deck[k] -= 1
    s.hand.append(k)


def opp_card(s):
    return s.ot > 0 or "N" in s.lock


# ---- moves. Each is (label, tags, source, pre, main): tags tell which hand trap can stop it
# (a = 灰流うらら, m = 泡影/ヴェーラー on the source monster, w = 屋敷わらし). ``pre`` is what
# happens even when the effect is negated (costs, once-per-turn, the forced effects of the
# targets).


class Move:
    __slots__ = ("label", "main", "pre", "src", "tags")

    def __init__(self, label, tags, src, pre, main):
        self.label, self.tags, self.src, self.pre, self.main = label, tags, src, pre, main


def pu_note(targets, choice):
    notes = [N[c] for m, c in zip(targets, choice, strict=True) if m[0] == "PU" and c]
    return f" [プニコール②: {'・'.join(notes)}をPゾーンへ]" if notes else ""


def targeted(s0, idxs):
    """[(choice tuple, note)] for the targets at ``idxs`` of ``s0.mons``."""
    ms = [s0.mons[i] for i in idxs]
    pus = [m for m in ms if m[0] == "PU" and live(m)]
    out = []
    for ch in pmon_choices(s0, len(pus)) if pus else [()]:
        it = iter(ch)
        full = tuple(next(it) if (m[0] == "PU" and live(m)) else None for m in ms)
        out.append((full, pu_note(ms, full)))
    return out


def fire_all(s, idxs, choice):
    ms = [s.mons[i] for i in idxs]
    for m, c in zip(ms, choice, strict=True):
        fire(s, m, c)
    return ms


def distinct(s0, pred):
    """Indices of monsters satisfying ``pred``, one per distinct (code, flags, materials)."""
    seen, out = set(), []
    for i, m in enumerate(s0.mons):
        sig = (m[0], m[1], tuple(sorted(m[2])))
        if pred(m) and sig not in seen:
            seen.add(sig)
            out.append(i)
    return out


def combos(s0, idxs, sizes):
    seen, out = set(), []
    for n in sizes:
        for c in itertools.combinations(idxs, n):
            sig = tuple(sorted((s0.mons[i][0], s0.mons[i][1], tuple(s0.mons[i][2])) for i in c))
            if sig not in seen:
                seen.add(sig)
                out.append(c)
    return out


def moves(t):
    s0 = thaw(t)
    out = []

    def M(label, tags, src, pre, main):
        out.append(Move(label, tags, src, pre, main))

    def nop(s):
        return None

    H = Counter(s0.hand)
    D = {k for k in DK if s0.deck[k] > 0}
    opt = s0.opt
    pin = [i for i, m in enumerate(s0.mons) if m[0] in PIN]

    if s0.pend:
        return pending_moves(s0, t)

    # normal summon
    if not s0.ns and room_main(s0):
        for k in sorted(set(H) & L4):

            def r(s, k=k):
                s.hand.remove(k)
                s.ns = True
                summon(s, k, "ns")

            M(f"通常召喚 {N[k]}", "", None, r, nop)
    # ペロロ① (hand)
    if "PE" in H and "PE1" not in opt and opp_card(s0) and room_main(s0):

        def r(s):
            s.opt.add("PE1")
            s.hand.remove("PE")
            summon(s, "PE", "hand")

        M("ペロロ① (手札から特殊召喚)", "", None, r, nop)
    # ペロロ② / ラパパン② (searches)
    for k, o, pool in (("PE", "PE2", ("PU", "RA", "PO")), ("RA", "RA2", ("PL", "CI", "DV"))):
        srcs = distinct(s0, lambda m, k=k: m[0] == k and live(m))
        if srcs and o not in opt:
            for x in pool:
                if x in D:

                    def pre(s, o=o):
                        s.opt.add(o)

                    def main(s, x=x):
                        search(s, x)

                    M(f"{N[k]}② ({N[x]}をサーチ)", "am", srcs[0], pre, main)
    # ラパパン① (hand): target a non-FIRE ピィニャ monster
    if "RA" in H and "RA1" not in opt:
        for i in distinct(s0, lambda m: m[0] in PIN and m[0] != "RA"):
            for ch, note in targeted(s0, [i]):

                def pre(s, i=i, ch=ch):
                    s.opt.add("RA1")
                    fire_all(s, [i], ch)

                def main(s):
                    if room_main(s):
                        s.hand.remove("RA")
                        summon(s, "RA", "hand")

                M(f"ラパパン① ({N[s0.mons[i][0]]}を対象){note}", "", None, pre, main)
    # ポッポム①: target a non-WIND ピィニャ monster, Special Summon one of another attribute
    if "PO1" not in opt:
        srcs = distinct(s0, lambda m: m[0] == "PO" and live(m))
        if srcs:
            for i in distinct(s0, lambda m: m[0] in PIN and m[0] != "PO"):
                a = ATTR[s0.mons[i][0]]
                for x in PINMAIN:
                    if x not in D or ATTR[x] == a:
                        continue
                    for ch, note in targeted(s0, [i]):

                        def pre(s, i=i, ch=ch):
                            s.opt.add("PO1")
                            fire_all(s, [i], ch)
                            lock(s, "I")

                        def main(s, x=x):
                            if room_main(s):
                                s.deck[x] -= 1
                                summon(s, x, "deck")

                        tags = "m" if protected([s0.mons[i]]) else "am"
                        M(
                            f"ポッポム① ({N[s0.mons[i][0]]}を対象、{N[x]}をデッキから){note}",
                            tags,
                            srcs[0],
                            pre,
                            main,
                        )
    # プニコール① (hand / graveyard): target a ピィニャ monster, Special Summon this, return it
    if "PU1" not in opt:
        for where in ("hand", "gy"):
            if "PU" not in getattr(s0, where):
                continue
            for i in distinct(s0, lambda m: m[0] in PIN):
                for ch, note in targeted(s0, [i]):

                    def pre(s, i=i, ch=ch, where=where):
                        s.opt.add("PU1")
                        s.tmp = fire_all(s, [i], ch)[0]

                    def main(s, where=where):
                        tgt = s.tmp
                        if not room_main(s):
                            return
                        getattr(s, where).remove("PU")
                        summon(s, "PU", where, "b")
                        if tgt in s.mons:
                            leave(s, tgt, "hand")

                    prot = protected([s0.mons[i]])
                    tags = "" if where == "hand" or prot else "w"
                    w = "手札" if where == "hand" else "墓地"
                    M(
                        f"プニコール① ({w}から、{N[s0.mons[i][0]]}を対象){note}",
                        tags,
                        None,
                        pre,
                        main,
                    )
    # プラネット (activation)
    if "PL" in H and "PLact" not in opt and not s0.fs:
        for x in [*[k for k in PINCARDS if k != "PL" and k in D], None]:

            def pre(s):
                s.opt.add("PLact")
                s.hand.remove("PL")
                s.fs = "PL"

            def main(s, x=x):
                if x:
                    search(s, x)

            M(
                f"プラネット発動 ({N[x]}をサーチ)" if x else "プラネット発動",
                "a" if x else "",
                None,
                pre,
                main,
            )
    # プラネット②: target a 幻想魔族 monster (only targets with a forced effect matter)
    if s0.fs == "PL" and "PL2" not in opt:
        for i in distinct(s0, lambda m: m[0] in TRIG and live(m)):
            for ch, note in targeted(s0, [i]):

                def pre(s, i=i, ch=ch):
                    s.opt.add("PL2")
                    fire_all(s, [i], ch)

                M(f"プラネット② ({N[s0.mons[i][0]]}を対象){note}", "", None, pre, nop)
    # サークル① (hand or set): a token for the controller of the targeted monster
    if "CI1" not in opt and ("CI" in H or "CI" in s0.st):
        where = "hand" if "CI" in H else "st"
        if where == "st" or stroom(s0):
            idxs = distinct(s0, lambda m: m[0] in TRIG and live(m))
            others = distinct(s0, lambda m: not (m[0] in TRIG and live(m)))
            for i in [*idxs, *others[:1]]:
                for ch, note in targeted(s0, [i]):

                    def pre(s, i=i, ch=ch, where=where):
                        s.opt.add("CI1")
                        getattr(s, where).remove("CI")
                        fire_all(s, [i], ch)
                        token(s, True)
                        s.gy.append("CI")

                    M(f"サークル① ({N[s0.mons[i][0]]}を対象){note}", "", None, pre, nop)
            if s0.ot:

                def pre(s, where=where):
                    s.opt.add("CI1")
                    getattr(s, where).remove("CI")
                    token(s, False)
                    s.gy.append("CI")

                M("サークル① (相手のトークンを対象)", "", None, pre, nop)
    # サークル② (graveyard): Fusion Summon パーティー with materials that include a token, ours or
    # the opponent's (ocgsim script: the set of materials only has to contain a token)
    if "CI" in s0.gy and "CI2" not in opt and "PT" in s0.ex:
        own_t = [i for i, m in enumerate(s0.mons) if m[0] in ("TK", "NB")]
        if own_t or s0.ot:
            for i in distinct(s0, lambda m: m[0] in PIN):
                for ko in sorted({0, min(1, len(own_t)), len(own_t)}):
                    for kt in sorted({0, min(1, s0.ot), s0.ot}):
                        if ko + kt == 0:  # パーティー: 1 ピィニャ + 1 or more tokens
                            continue

                        def pre(s, i=i, ko=ko, kt=kt):
                            s.opt.add("CI2")
                            s.gy.remove("CI")
                            s.ban.append("CI")
                            mat = s.mons[i]
                            toks = [m for m in s.mons if m[0] in ("TK", "NB")][:ko]
                            for m in [mat, *toks]:
                                leave(s, m, "gy")
                            s.ot -= kt
                            if room_ex(s):
                                take_ex(s, "PT")
                                summon(s, "PT", "ex")
                                if "PT1" not in s.opt:
                                    s.pend.append(f"PT1:{ko + kt}")

                        mats = [N[s0.mons[i][0]]]
                        mats += [f"トークン{ko}体"] * bool(ko) + [f"相手のトークン{kt}体"] * bool(
                            kt
                        )
                        M(
                            f"サークル② ({'＋'.join(mats)}でパーティー)",
                            "",
                            None,
                            pre,
                            nop,
                        )
    # Synchro Summon (パレード: level 8, アイトワラス: level 5 with a 幻想魔族 tuner)
    tuners = distinct(s0, lambda m: m[0] in ("RA", "PO"))
    toks = [i for i, m in enumerate(s0.mons) if m[0] == "TK"]
    for ti in tuners:
        sets = []
        if "PR" in s0.ex:
            for j in distinct(s0, lambda m: m[0] in ("PE", "KR")):
                sets.append(("PR", [j]))
            if len(toks) >= 4:
                sets.append(("PR", toks[:4]))
        if "AI" in s0.ex and toks:
            sets.append(("AI", toks[:1]))
        for target, mats in sets:

            def pre(s, ti=ti, mats=mats, target=target):
                ms = [s.mons[ti]] + [s.mons[j] for j in mats]
                for m in ms:
                    leave(s, m, "gy")
                if room_ex(s):
                    take_ex(s, target)
                    summon(s, target, "ex")
                    o = "PR1" if target == "PR" else "AI1"
                    if o not in s.opt:
                        s.pend.append(o)

            names = "＋".join(N[s0.mons[j][0]] for j in [ti, *mats])
            M(f"S召喚 {N[target]} ({names})", "", None, pre, nop)
    # Xyz Summon
    tok_any = s0.ot > 0 or any(m[0] in ("TK", "NB") for m in s0.mons)
    if "PX" in s0.ex:
        if tok_any:
            for i in distinct(s0, lambda m: m[0] in L8):

                def pre(s, i=i):
                    base = s.mons[i]
                    mats = [base[0], *base[2]]
                    s.mons.remove(base)
                    take_ex(s, "PX")
                    m = summon(s, "PX", "ex")
                    m[2] = mats

                M(f"X召喚 プププニコール ({N[s0.mons[i][0]]}に重ねて)", "", None, pre, nop)
        for c in combos(s0, [i for i, m in enumerate(s0.mons) if m[0] in L8], (2, 3)):

            def pre(s, c=c):
                ms = [s.mons[i] for i in c]
                mats = [leave(s, m, "mat") for m in ms]
                take_ex(s, "PX")
                m = summon(s, "PX", "ex")
                m[2] = mats

            M(
                f"X召喚 プププニコール ({'＋'.join(N[s0.mons[i][0]] for i in c)})",
                "",
                None,
                pre,
                nop,
            )
    if "FB" in s0.ex:
        for c in combos(s0, [i for i, m in enumerate(s0.mons) if m[0] in L4], (2,)):

            def pre(s, c=c):
                ms = [s.mons[i] for i in c]
                mats = [leave(s, m, "mat") for m in ms]
                take_ex(s, "FB")
                m = summon(s, "FB", "ex")
                m[2] = mats

            M(
                f"X召喚 フォボスコボス ({'＋'.join(N[s0.mons[i][0]] for i in c)})",
                "",
                None,
                pre,
                nop,
            )
    # プププニコール①: attach up to three other ピィニャ monsters (each target fires first)
    for xi in distinct(s0, lambda m: m[0] == "PX" and live(m) and "1" not in m[1]):
        others = [i for i in pin if i != xi]
        for c in combos(s0, others, (1, 2, 3)):
            for ch, note in targeted(s0, list(c)):

                def pre(s, xi=xi, c=c, ch=ch):
                    px = s.mons[xi]
                    flag(px, "1")
                    s.tmp = (px, fire_all(s, list(c), ch))

                def main(s):
                    px, ms = s.tmp
                    for m in ms:
                        if m in s.mons:
                            px[2].append(leave(s, m, "mat"))

                names = "・".join(N[s0.mons[i][0]] for i in c)
                M(f"プププニコール① ({names}を素材に){note}", "m", xi, pre, main)
    # Pendulum Summon from the hand (scales 0 and 9)
    if "PS" not in opt and "PT" in s0.pz and "PR" in s0.pz:
        cand = [k for k in s0.hand if k in PSUM]
        room = 5 - used_main(s0)
        seen = set()
        for n in range(1, min(len(cand), room) + 1):
            for c in itertools.combinations(sorted(cand), n):
                if c in seen:
                    continue
                seen.add(c)

                def pre(s, c=c):
                    s.opt.add("PS")
                    for k in c:
                        s.hand.remove(k)
                        summon(s, k, "p")

                M(f"P召喚 ({'・'.join(N[k] for k in c)})", "", None, pre, nop)
    # パーティーのP効果 (4 tokens or more on the field): a ピィニャ card from deck / GY / banished
    if "PT" in s0.pz and "PTp" not in opt:
        tot = s0.ot + sum(1 for m in s0.mons if m[0] == "TK")
        if tot >= 4:
            for where in ("deck", "gy", "ban"):
                pool = D if where == "deck" else set(getattr(s0, where))
                for x in PINCARDS:
                    if x not in pool:
                        continue

                    def pre(s):
                        s.opt.add("PTp")

                    def main(s, x=x, where=where):
                        if where == "deck":
                            search(s, x)
                        else:
                            getattr(s, where).remove(x)
                            s.hand.append(x)

                    w = {"deck": "デッキ", "gy": "墓地", "ban": "除外"}[where]
                    tags = "a" if where == "deck" else "w"
                    M(f"パーティーのP効果 ({w}から{N[x]})", tags, None, pre, main)
    # 幻惑の見習い魔術師① (discard a card)
    if "MN" in H and "MNp" not in opt and room_main(s0) and len(s0.hand) >= 2:
        rest = Counter(s0.hand)
        rest["MN"] -= 1
        for x in sorted(k for k, n in rest.items() if n > 0):

            def pre(s, x=x):
                s.opt.add("MNp")
                s.hand.remove("MN")
                s.hand.remove(x)
                s.gy.append(x)
                summon(s, "MN", "hand")

            M(f"見習い魔術師① ({N[x]}を捨てて特殊召喚)", "", None, pre, nop)
    # set
    for k in ("DV", "CI"):
        if k in H and k not in s0.st and stroom(s0):

            def pre(s, k=k):
                s.hand.remove(k)
                s.st.append(k)

            M(f"セット {N[k]}", "", None, pre, nop)
    return out


def pending_moves(s0, t):
    out = []
    D = {k for k in DK if s0.deck[k] > 0}

    def M(label, tags, src, pre, main):
        out.append(Move(label, tags, src, pre, main))

    def nop(s):
        return None

    for p in sorted(set(s0.pend)):

        def done(s, p=p):
            s.pend.remove(p)
            s.opt.add(p.split(":")[0])

        def skip(s, p=p):
            s.pend.remove(p)

        M("", "", None, skip, nop)  # decline
        if p == "KR1":
            srcs = distinct(s0, lambda m: m[0] == "KR" and live(m))
            if srcs:
                for x in KR_SS:
                    if x in D:

                        def main(s, x=x):
                            if room_main(s):
                                s.deck[x] -= 1
                                summon(s, x, "deck", "e")

                        M(f"綺羅星① ({N[x]}をデッキから)", "am", srcs[0], done, main)
        elif p == "MN2":
            srcs = distinct(s0, lambda m: m[0] == "MN" and live(m))
            if srcs:
                for x in ILLUSION_SEARCH:
                    if x in D:

                        def main(s, x=x):
                            search(s, x)

                        M(f"見習い魔術師② ({N[x]}をサーチ)", "am", srcs[0], done, main)
        elif p == "PR1":
            prs = [i for i, m in enumerate(s0.mons) if m[0] == "PR"]
            src = prs[-1]
            mon_t = distinct(s0, lambda m: m[0] in PIN)
            mon_t = [i for i in mon_t if i != src or len(prs) > 1]
            other = [(None, k) for k in sorted(set(s0.pz))] + ([(None, "PL")] if s0.fs else [])
            for i, name in [(i, s0.mons[i][0]) for i in mon_t] + other:
                for x in PINCARDS:
                    if x not in D or x == name:
                        continue
                    for ch, note in targeted(s0, [i]) if i is not None else [((), "")]:

                        def pre(s, i=i, ch=ch, done=done):
                            done(s)
                            if i is not None:
                                fire_all(s, [i], ch)

                        def main(s, x=x):
                            search(s, x)

                        prot = i is not None and protected([s0.mons[i]])
                        M(
                            f"パレード① ({N[name]}を対象、{N[x]}をサーチ){note}",
                            "m" if prot else "am",
                            src,
                            pre,
                            main,
                        )
        elif p == "AI1":
            src = next(i for i, m in enumerate(s0.mons) if m[0] == "AI")
            if opp_card(s0):
                for i in distinct(s0, lambda m: m[0] in TRIG or m[0] == "TK"):
                    for ch, note in targeted(s0, [i]):

                        def pre(s, i=i, ch=ch, done=done):
                            done(s)
                            s.tmp = fire_all(s, [i], ch)[0]

                        def main(s):
                            m = s.tmp
                            if m in s.mons:
                                leave(s, m, "hand")
                            if s.ot:
                                s.ot -= 1
                            else:
                                s.lock = s.lock.replace("N", "")

                        M(
                            f"アイトワラス① (自分の{N[s0.mons[i][0]]}と相手のトークンを手札へ)"
                            + note,
                            "m",
                            src,
                            pre,
                            main,
                        )
        elif p.startswith("PT1"):
            n = int(p.split(":")[1])
            src = next(i for i, m in enumerate(s0.mons) if m[0] == "PT")
            idxs = distinct(s0, lambda m: m[0] in TRIG and live(m))
            for c in combos(s0, idxs, range(1, min(n, 3) + 1)):
                for ch, note in targeted(s0, list(c)):

                    def pre(s, c=c, ch=ch, done=done):
                        done(s)
                        s.tmp = fire_all(s, list(c), ch)

                    def main(s):
                        for m in s.tmp:
                            if m in s.mons:
                                leave(s, m, "hand")

                    names = "・".join(N[s0.mons[i][0]] for i in c)
                    M(f"パーティー① ({names}を手札へ){note}", "m", src, pre, main)
    return out


def successors(t):
    out = []
    for mv in moves(t):
        s = thaw(t)
        mv.pre(s)
        mv.main(s)
        out.append((s.freeze(), mv.label))
    return out


# ---- the opponent's turn


def bonus_tokens(t):
    """Our tokens that can still be made on the opponent's turn (before they are needed).

    サークル (set) on ペロロ makes two (its own and ペロロ③); プニコール① from the hand or the
    graveyard on ペロロ makes one (ペロロ③). Both can be used: the once-per-turn limits start again.
    """
    codes = [m[0] for m in t[5] if "e" not in m[1]]
    pe = "PE" in codes
    b = 0
    if "CI" in t[6]:
        b += 1 + pe
    if pe and ("PU" in t[0] or "PU" in t[2]):
        b += 1
    room = 5 - (
        sum(1 for c in codes if c not in EXK) + max(0, sum(1 for c in codes if c in EXK) - 1)
    )
    return min(b, max(room, 0))


def evaluate(t):
    """(value, parts) of the interruptions that ``t`` leaves for the opponent's turn."""
    mons = [m for m in t[5] if "e" not in m[1]]
    codes = [m[0] for m in mons]
    tm = codes.count("TK")
    nb = codes.count("NB")
    ot = t[12]
    v = 0.0
    p = []
    if any(m[0] == "FB" and m[2] for m in mons):
        v += 1
        p.append("フォボスコボス①")
    # Our tokens are spent in the order that is worst for us but still open to us: ダイブ① (needs
    # one, keeps it) and パーティー② (releases one) can answer the first effects. プププニコール②
    # can only be activated while a 幸せの欠片トークン is on the field (the ocgsim script; the text
    # does not say), and the effect it rewrites destroys one of the opponent's choice (ours first).
    # パレード② only answers a summon from the Extra Deck, which tends to come later.
    mine = tm + bonus_tokens(t)
    if "DV" in t[6] and mine >= 1:
        v += 1
        p.append("ダイブ①")
    if "PT" in codes and nb + mine >= 1:
        v += 1
        if nb:
            nb -= 1
        else:
            mine -= 1
        p.append("パーティー②の無効")
    mats = sum(len(m[2]) for m in mons if m[0] == "PX")
    uses = min(mats, mine + ot)
    if uses:
        v += W_PX * uses
        p.append(
            f"プププニコール②×{uses}" + (f" (素材{mats}、トークン不足)" if uses < mats else "")
        )
    mine -= min(mine, uses)
    if "PR" in codes and nb + mine >= 1:
        v += 1
        p.append("パレード②の召喚無効")
    if t[8] == "PL" and tm >= 1:
        v += DRAW
        p.append("プラネット③のドロー")
    if "PR" in t[7] and tm + ot >= 3:
        p.append("(パレードのP効果: 対象をとらない効果を受けない)")
    if bonus_tokens(t):
        p.append(f"(相手ターンに作れるトークン{bonus_tokens(t)})")
    if t[8] == "PL" and ot:
        p.append("(相手もプラネット③で1枚引ける)")
    if ot >= 5:
        p.append("(相手のメインモンスターゾーンが全て埋まる)")
    if FILL and ot:
        v += FILL * ot
        p.append(f"相手のトークン{ot}×{FILL:g} (fill)")
    return v, tuple(p)


# ---- interface used by search.py


def configure(lock=None, count=None, px=None, draw=None, facedown=None, fill=None):
    """Set the weights, the reading of プニコール② and which draws keep states apart."""
    global COUNT, W_PX, DRAW, FACEDOWN, FILL
    if fill is not None:
        FILL = fill
    if count is not None:
        COUNT = count
    if px is not None:
        W_PX = px
    if draw is not None:
        DRAW = draw
    if facedown is not None:
        FACEDOWN = int(facedown)


def key(t):
    return hash(t[:15])


def pending(t):
    return bool(t[13])


def counters(t):
    """(draws by フワロス, draws by 増殖するG, number of summons)."""
    return t[15]


def potential(t, v):
    """Order of the beam: the value of the board plus what can still be used this turn."""
    codes = [m[0] for m in t[5]]
    p = 10 * v
    p += 1.2 * sum(1 for c in codes if c in PIN) + 0.5 * codes.count("TK") + 0.3 * t[12]
    p += 0.6 * sum(1 for c in t[0] if c in PINCARDS) + 0.8 * len(t[7])
    p += 0.5 * sum(len(m[2]) for m in t[5])
    keys = ("PE1", "PE2", "RA1", "RA2", "PO1", "PU1", "PLact", "PL2", "CI1", "CI2", "PS", "PTp")
    p += 0.3 * sum(1 for k in keys if k not in t[10])
    return p + (3 if t[13] else 0)


def answer(s, trap):
    """The negate already on our field that stops ``trap``: "PT", "PX" or None.

    ``trap`` is うらら, わらし, ニビル (monster effects that target nothing) or
    ヴェーラー. パーティー② (once per turn; the opponent's turn has its own) negates an effect
    that targets nothing by releasing one of our tokens. プププニコール② rewrites any monster
    effect of the opponent, but only while a 幸せの欠片トークン is on the field (ocgsim script).
    泡影 is a trap: neither stops it.
    """
    own = any(m[0] == "TK" for m in s.mons)
    pt = any(m[0] == "PT" and live(m) for m in s.mons)
    if trap != "ヴェーラー" and own and pt and "PT2" not in s.opt:
        return "PT"
    if (own or s.ot) and any(m[0] == "PX" and live(m) and m[2] for m in s.mons):
        return "PX"
    return None


def pay(s, how):
    """Pay for the answer ``how``. The token is taken after our effect resolved; ours first."""
    own = [m for m in s.mons if m[0] == "TK"]
    if how == "PT":
        s.opt.add("PT2")
    else:
        px = next((m for m in s.mons if m[0] == "PX" and live(m) and m[2]), None)
        if px is not None:
            s.gy.append(px[2].pop())
    if own:
        s.mons.remove(own[0])
    elif how == "PX" and s.ot:
        s.ot -= 1


def negated(t, label):
    """{hand trap: state} after the opponent uses it on the effect ``label`` activated in ``t``.

    If a negate already on our field can stop the hand trap, the state is the one where we use it
    and our effect resolves (another valid line for us, so the value stays a lower bound).
    "泡影/ヴェーラー" is the worse of the two: 泡影 can be activated from the hand only while the
    opponent controls no card (our tokens on their field stop it), and nothing of ours stops it.
    """
    out = {}
    for mv in moves(t):
        if mv.label != label or not mv.tags:
            continue
        s = thaw(t)
        mv.pre(s)
        for tag, trap in (("a", "うらら"), ("w", "わらし")):
            if tag not in mv.tags:
                continue
            how = answer(thaw(t), trap) and answer(s, trap)
            if how:
                r = thaw(t)
                mv.pre(r)
                mv.main(r)
                pay(r, how)
                out[trap] = r.freeze()
            else:
                out[trap] = s.freeze()
        if "m" in mv.tags and mv.src is not None:
            q = thaw(t)
            mv.pre(q)
            how = None if t[12] == 0 else answer(thaw(t), "ヴェーラー") and answer(q, "ヴェーラー")
            src = t[5][mv.src]
            for m in q.mons:
                if m[0] == src[0] and live(m):
                    # 泡影 / ヴェーラー target it, so its own forced effect resolves first
                    # (moves tagged "m" never target their own source: unused in this chain)
                    fire(q, m)
                    if not how:
                        flag(m, "n")
                    break
            if how:
                mv.main(q)
                pay(q, how)
            out["泡影/ヴェーラー"] = q.freeze()
    return out


def nibiru(t):
    """State after 原始生命態ニビル, or None if it cannot be summoned here.

    A negate already on our field (answer) stops it: then only its cost is paid. Otherwise
    パレードのP効果 (3 tokens or more) keeps our ピィニャ effect monsters: ニビル does not target.
    """
    s = thaw(t)
    if not s.mons or s.nsum < 5 or s.pend:
        return None
    how = answer(s, "ニビル")
    if how:
        pay(s, how)
        return s.freeze()
    guard = "PR" in s.pz and s.ot + sum(1 for m in s.mons if m[0] == "TK") >= 3
    for m in list(s.mons):
        if guard and m[0] in PIN:
            continue
        leave(s, m, "gy")
    s.ot = 0
    s.mons.append(["NB", "", []])
    lock(s, "N")
    return s.freeze()


def describe(t):
    def mon(m):
        x = N[m[0]]
        if m[2]:
            x += f"(素材{len(m[2])})"
        if "e" in m[1]:
            x += "[EPに手札へ]"
        return x

    mons = "・".join(mon(m) for m in t[5] if m[0] != "TK") or "なし"
    tk = sum(1 for m in t[5] if m[0] == "TK")
    pz = "・".join(N[k] for k in t[7]) or "なし"
    fs = "プラネット" if t[8] else "フィールド魔法なし"
    st = "・".join(N[k] for k in t[6]) or "なし"
    return (
        f"場 {mons}＋トークン{tk} / Pゾーン {pz} / {fs} / 伏せ {st}"
        f" / 相手のトークン{t[12]} / 手札 {len(t[0])}枚"
    )
