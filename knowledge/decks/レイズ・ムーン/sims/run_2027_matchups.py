"""2027-01 の構築で、3デッキとの当たりを同じ前提で並べるモデル。

A. 先攻: 立てたノーモアベットが、相手の返しのターンに残る確率。
  - 相手のサーチは「1枚ドロー」になる (ocgsim で確認)。その分を引いた後、
    サーチなしで届く突破の手段を数える。
  - 突破の手段: 攻2100を超えるモンスター (アマゾネスは《剣聖》、
    ウィッチクラフトは《マルカ》・賢王など、光と闇は《ブラック・マジシャン》・
    《超魔剣士》など) と、《大義賊》のリリース。
  - 止める札: うらら・ヴェーラー・しぐれ (当たる手段だけ) と、《煌めき》からの
    《ジャックポット》(守2800・①でほかを攻撃させない)。サイド後は《デッキロック》も。
  - 数えないもの: G・ニビル・ラピ③・相手ターンに引いたレイズ・ムーン (低く出る側)、
    相手が《デッキロック》や《煌めき》を除く手段 (高く出る側)。
B. 後攻: 相手の1ターン目の結果を「最大・途中・止まる」に分けた確率。
  - どの札がどの初動に効くかは、knowledge/combos/ の再生の結果から置いた。
  - 「途中」= 無効にする手段が1〜2個だけ残った盤面。
手札の中身だけを見る粗いモデルで、勝率ではない。3デッキを比べるために使う。
訂正 (2027-01-02): アマゾネスの B は「止まる」を高く数えていた (初動3枚と、《救出劇》《魅惑の舞い》
で続ける手を数えていない)。アマゾネスの後攻は run_amazoness_2027.py を使う。
使い方: python3 run_2027_matchups.py [試行回数]
"""

import random
import sys
from collections import Counter

N = int(sys.argv[1]) if len(sys.argv) > 1 else 40000


def fill(size, **cards):
    deck = Counter(cards)
    deck["x"] = size - sum(deck.values())
    return deck


AMA = fill(
    40,
    呪印=3,
    戦士長=3,
    蹴殺=2,
    王女=1,
    魅惑=3,
    叫声=3,
    増援=1,
    三面鏡=1,
    羅刹=2,
    救出劇=3,
    うらら=2,
)
WC = fill(
    42,
    スプーン=3,
    賢王=2,
    聖夜行=2,
    書簡=2,
    統轄=2,
    到達=2,
    クリエイション=1,
    マルカ=1,
    ジェニー=1,
    シュミッタ=1,
    テラコッタン=1,
    ヴェール=1,
    侍女=1,
    アルル=1,
    クロウリー=1,
    サンドリヨン=1,
    レグルス=1,
    皇国=1,
    セレブ=2,
    ディスト=1,
    光の涙=1,
    眼光=1,
    POTD=3,
    うらら=2,
)
# よっしー・まゆぅふ run 3 大義賊; here they take the place of やす。's 3 プルリア
WC_T = WC + Counter(大義賊=3) - Counter(x=3)
LD_R = fill(
    41,
    黒き=1,
    光闇=1,
    グリフォー=3,
    超魔=3,
    スカル=1,
    ブラマジ=1,
    イリュ=1,
    ソウルズ=1,
    ロッド=2,
    王しも=1,
    儀式=1,
    要録=1,
    準備=3,
    カーテン=3,
    魂=1,
    眼光=1,
    魔導陣=1,
    二つ=2,
    アルル=1,
    うらら=2,
)
LD_S = fill(
    40,
    黒き=1,
    光闇=1,
    グリフォー=3,
    超魔=3,
    スカル=2,
    ブラマジ=1,
    イリュ=1,
    ソウルズ=1,
    ロッド=1,
    アルル=1,
    大義賊=3,
    カーテン=3,
    準備=2,
    儀式=1,
    魂=1,
    眼光=1,
    要録=1,
    二つ=2,
    うらら=2,
)

RM = dict(LV7=15, スクイーズ=3, 星々=3, 街=3, 煌めき=3, 副葬=1, 壺=1, 蘇生=2)
MINE = {
    "1戦目": fill(40, **RM, うらら=2, G=1, しぐれ=1, ヴェーラー=3, ニビル=2),
    "先攻・サイド後 (ニビル2→デッキロック2)": fill(
        40, **RM, うらら=2, G=1, しぐれ=1, ヴェーラー=3, デッキロック=2
    ),
}

# A line to beat ノーモアベット: (uses the Normal Summon or not, stoppers from hand,
# stopped by ジャックポット)
NS, FREE = "ns", "free"


def lines_ama(h, draw, lock):
    used, ns = set(), None
    mons = ("呪印", "戦士長", "蹴殺", "王女")
    while not lock:
        c = next((c for c in ("叫声", "増援", "三面鏡") if h[c] and c not in used), None)
        if c is None:
            if ns is None and sum(h[m] for m in mons) < 2 and not h["戦士長"]:
                c = "呪印" if h["呪印"] else "魅惑" if h["魅惑"] else None
            if c is None:
                break
            ns = c
        h[c] -= 1
        used.add(c)
        draw(h)
    m = sum(h[c] for c in mons)
    out = []
    if h["戦士長"] and ns != "魅惑" and not lock:
        out.append((FREE, {"うらら", "ヴェーラー", "しぐれ"}, True))
    if (ns is None and h["呪印"] and m >= 2) or (ns == "呪印" and m):
        out.append((NS, {"ヴェーラー"}, True))
    if ns is None and h["蹴殺"] and m >= 2 and not lock:
        out.append((NS, {"ヴェーラー"}, True))
    if "三面鏡" in used and m >= 2:
        out.append((FREE, set(), True))
    if h["救出劇"] and not lock and (ns == "呪印" or (ns is None and m)):
        out.append((NS, {"うらら", "ヴェーラー"}, True))
    return out


def lines_wc(h, draw, lock):
    used = set()
    search = (
        "スプーン",
        "書簡",
        "統轄",
        "到達",
        "クリエイション",
        "聖夜行",
        "皇国",
        "マルカ",
        "賢王",
    )
    while not lock:
        c = next((c for c in search if h[c] and c not in used and (c != "賢王" or h[c] == 1)), None)
        if c == "賢王" and (h["聖夜行"] or "聖夜行" in used):
            c = None
        if c is None and h["ヴェール"] and used and "ヴェール" not in used and not h["レグルス"]:
            c = "ヴェール"
        if c is None:
            break
        h[c] -= 1
        used.add(c)
        draw(h)
    spells = sum(
        h[c]
        for c in (
            "書簡",
            "統轄",
            "到達",
            "クリエイション",
            "皇国",
            "セレブ",
            "光の涙",
            "眼光",
            "POTD",
        )
    )
    casters = (
        "スプーン",
        "賢王",
        "マルカ",
        "ジェニー",
        "シュミッタ",
        "テラコッタン",
        "ヴェール",
        "侍女",
        "アルル",
    )
    out = []
    if h["大義賊"]:
        out.append((NS, set(), False))
    if h["賢王"] and (h["聖夜行"] or "聖夜行" in used or h["賢王"] >= 2 or "賢王" in used):
        out.append((FREE, set(), True))
    if h["侍女"] and not lock:
        out.append((NS, {"うらら", "ヴェーラー"}, True))
    if (h["シュミッタ"] or h["ジェニー"]) and (spells or "聖夜行" in used) and not lock:
        out.append((NS, {"うらら"}, True))
    if h["クロウリー"] and any(h[c] for c in (*casters, "サンドリヨン", "レグルス")):
        out.append((NS, {"ヴェーラー"}, True))
    if h["レグルス"] and h["ヴェール"]:
        out.append((FREE, {"ヴェーラー", "しぐれ"}, True))
    return out


def lines_ld(h, draw, lock):
    used, ns = set(), None
    while not lock:
        searches = ("カーテン", "要録", "イリュ", "準備", "魔導陣")
        ready = any(h[c] and c not in used for c in searches)
        if h["魂"] and ready and not (h["ソウルズ"] or h["王しも"]):
            # 《魂のしもべ》 puts ソウルズ on top, the next rewritten search draws it
            h["魂"] -= 1
            h["ソウルズ"] += 1
        c = next(
            (c for c in ("カーテン", "要録", "イリュ", "魔導陣") if h[c] and c not in used), None
        )
        if c is None and h["準備"]:
            c = "準備"
        if c is None and "心" not in used and h["グリフォー"] + h["超魔"]:
            c = "グリフォー" if h["グリフォー"] else "超魔"
            used |= {"心", "墓地"}
        if c is None and ns is None and h["ロッド"] and not h["大義賊"]:
            c = ns = "ロッド"
        if c is None:
            break
        h[c] -= c != "イリュ"
        used.add(c)
        draw(h)
    ritual = h["黒き"] + h["光闇"]
    spell = sum(h[c] for c in ("儀式", "要録", "準備", "カーテン", "魂", "眼光", "魔導陣"))
    out = []
    if h["大義賊"] and ns is None:
        out.append((NS, set(), False))
    if h["ソウルズ"] or (h["王しも"] and spell):
        out.append((FREE, set(), True))
    swordsman = h["超魔"] and ritual + h["イリュ"]
    if swordsman or (h["儀式"] and ritual and h["グリフォー"] + h["超魔"]):
        # ATK 3000: with ジャックポット in the way it needs its ③
        out.append((FREE, set(), "ヴェーラー"))
    if h["スカル"] and ("墓地" in used or h["グリフォー"] + h["超魔"]):
        out.append((FREE, set(), True))
    return out


def stopped(lines, traps, jackpot):
    """Can we stop every line? The opponent makes at most one Normal Summon."""
    need = []
    for kind, stop, by_jackpot in lines:
        if jackpot and by_jackpot is True:
            continue
        if jackpot and by_jackpot == "ヴェーラー":
            stop = stop | {"ヴェーラー"}
        need.append((kind, stop))
    free = [s for k, s in need if k == FREE]
    options = [s for k, s in need if k == NS] or [None]
    return all(match(free + ([s] if s is not None else []), traps) for s in options)


def match(needs, traps):
    if not needs:
        return True
    first, *rest = sorted(needs, key=len)
    return any(traps[t] and match(rest, traps - Counter([t])) for t in first)


def sample(deck, k, rng):
    return Counter(rng.sample(list(deck.elements()), k))


def part_a(mine, opp, lines, seen, rng, lock_side=False):
    alone = held = trials = 0
    while trials < N:
        cards = rng.sample(list(mine.elements()), seen)
        me, early = Counter(cards), Counter(cards[:-1])  # the last one is drawn in their turn
        if early["LV7"] < 2:
            continue
        trials += 1
        lock = bool(early["デッキロック"])
        deck = list(opp.elements())
        rng.shuffle(deck)
        rest = iter(deck[6:])
        found = lines(Counter(deck[:6]), lambda h, rest=rest: h.update([next(rest)]), lock)
        alone += not found
        traps = Counter({t: me[t] for t in ("うらら", "ヴェーラー", "しぐれ")})
        traps["うらら"] = min(1, traps["うらら"])
        held += stopped(found, traps, bool(early["煌めき"]))
    return alone / trials, held / trials


def turn1(kind, h, me):
    """Board after the opponent's first turn: 0 stopped, 1 halfway, 2 full."""
    u, v, s = min(1, me["うらら"]), me["ヴェーラー"], min(1, me["しぐれ"])
    nib = me["ニビル"] > 0
    if kind == "ama":
        names = {c for c in ("呪印", "戦士長", "魅惑", "叫声", "三面鏡") if h[c]}
        if h["増援"] and not h["呪印"]:
            names.add("増援")
        k = len(names)
        if s and "戦士長" in names:
            k, s = k - 1, 0
        k -= u + v
        return 0 if k <= 0 else 1 if nib else 2
    if kind == "wc":
        names = [c for c in ("スプーン", "賢王", "統轄", "到達") if h[c]]
        night = [c for c in ("聖夜行", "書簡", "マルカ", "クリエイション", "サンドリヨン") if h[c]]
        if u:
            (names if names else night or [0]).pop()
        if not names and not night:
            return 0
        v += s
        r = 2
        if v:
            # ヴェール② negated: スプーン② still reaches ドラグーン,
            # 賢王 alone stops, 聖夜行 goes on
            r = 2 if night else 1 if "スプーン" in names else 0
            r = max(0, r - (v - 1))
        return min(r, 1) if nib else r
    curtain = h["カーテン"] > 0
    heart = h["グリフォー"] + h["超魔"] > 0 or h["要録"] > 0
    rod = h["準備"] + h["イリュ"] + h["ロッド"] > 0
    lines = [x for x, ok in (("rod", rod), ("heart", heart), ("curtain", curtain)) if ok]
    if u and lines:
        lines.pop()
    r = 2 if lines else 0
    for x in range(v + s):
        if ("rod" in lines and x < v) or "heart" in lines:
            lines.remove("rod" if "rod" in lines and x < v else "heart")
            r = 2 if lines else 0
        elif lines:  # 《カーテン》: ドラグーン and リトルナイト remain
            lines, r = [], 1
        elif r:
            r = 0
    return r


def part_b(mine, opp, kind, rng):
    out = Counter()
    for _ in range(N):
        cards = rng.sample(list(mine.elements()), 12)
        me = Counter(cards[:5])
        h = sample(opp, 5, rng)
        r = turn1(kind, h, me)
        # G / スクイーズ: unless うらら answers it, three more cards arrive during the combo
        if r == 2 and (me["G"] or me["スクイーズ"]) and not h["うらら"]:
            r = turn1(kind, h, Counter(cards[:8]))
            out["引いた"] += 1
        out[r] += 1
    return {k: v / N for k, v in out.items()}


if __name__ == "__main__":
    opps = (
        ("アマゾネス (たけっしー)", AMA, lines_ama, "ama"),
        ("ウィッチクラフト (やす。)", WC, lines_wc, "wc"),
        ("ウィッチクラフト (大義賊3の形)", WC_T, lines_wc, "wc"),
        ("光と闇 (リンドウ、大義賊0)", LD_R, lines_ld, "ld"),
        ("光と闇 (シバタ、大義賊3)", LD_S, lines_ld, "ld"),
    )
    for label, mine in MINE.items():
        print(f"A. 先攻 {label}: 見た枚数7/8/9。(妨害なしで残る) 止める札込みで残る")
        for name, opp, lines, _ in opps:
            r = [part_a(mine, opp, lines, seen, random.Random(1)) for seen in (7, 8, 9)]
            print(f"  {name}\t" + "\t".join(f"({a:.0%}) {b:.0%}" for a, b in r), flush=True)
    print("B. 後攻 1戦目: 止まる / 途中 / 最大 (うち G・スクイーズが通った)")
    for name, opp, _, kind in opps:
        r = part_b(MINE["1戦目"], opp, kind, random.Random(2))
        shares = " / ".join(f"{r.get(k, 0):.0%}" for k in (0, 1, 2))
        print(f"  {name}\t{shares} ({r['引いた']:.0%})", flush=True)
