"""3デッキとのマッチの見立て: 測った確率に「その状態になったときの勝率」(仮定) を掛けて合わせる。

測った値 (run_opp_turn_draws.py、2027-01-02):
  先攻: ノーモアベットが立ち、返しにも残る確率。後攻: 相手の1ターン目が 止まる / 途中 / 最大。
仮定 (Claude が置いた値。状態ごとの勝率はアマゾネスの後攻だけユーザーの回答から):
  先攻で残れば KEEP、《大義賊》で失えば ROBBED (ユーザーの体感「勝率が半分程度まで落ちる」、
  2027-01-02)、ほかの理由で残らなければ LOST。後攻は STATE。サイド後の後攻は +SIDE。
  サイド後の先攻は、ウィッチクラフト・光と闇が《大義賊》を入れてくる (入賞リストのサイドにある)。
マッチ: 1戦目の先攻・後攻は半々。2戦目からは負けた側が先攻 (分は数えない)。
仮定を上下に動かした幅も出す。使い方: python3 run_match_estimate.py
"""

import random

KEEP, ROBBED, LOST, SIDE = 0.85, 0.45, 0.30, 0.06
STATE = {"アマゾネス": (0.65, 0.10, 0.02)}  # 途中 = 2枚ともセットされている (ユーザー: ほぼ負け)
# 後攻は run_amazoness_2027.py で勝率まで測ったので、STATE を使わない (1戦目, サイド後)。
# サイド後は《ニビル》を残す《わらし》2・《宇宙》2 の案。《ニビル》も抜く 3・3 の案なら 0.28
SECOND = {"アマゾネス": (0.26, 0.31)}
OTHER = (0.65, 0.35, 0.03)
DECKS = {  # 先攻1戦目・先攻サイド後 (残る, 《大義賊》で失う), 後攻1戦目 (止まる, 途中, 最大)
    "アマゾネス": ((0.72, 0), (0.74, 0), (0.39, 0.22, 0.39)),
    "ウィッチクラフト (メイン大義賊0)": ((0.82, 0), (0.44, 0.41), (0.30, 0.30, 0.39)),
    "ウィッチクラフト (メイン大義賊3)": ((0.38, 0.46), (0.44, 0.41), (0.30, 0.30, 0.39)),
    "光と闇 (メイン大義賊0)": ((0.70, 0), (0.40, 0.40), (0.41, 0.11, 0.49)),
    "光と闇 (メイン大義賊3)": ((0.36, 0.44), (0.40, 0.40), (0.45, 0.10, 0.45)),
}


def match(first, second, first2, second2):
    """Best of three; the loser of a game goes first in the next one."""
    total = 0.0
    for p1 in (first, second):
        won = p1 * (second2 + (1 - second2) * first2)
        lost = (1 - p1) * first2 * second2
        total += (won + lost) / 2
    return total


def estimate(name, shift=0.0):
    a1, a2, turn = DECKS[name]
    state = STATE.get(name, OTHER)
    go_first = [
        p * (KEEP + shift) + q * (ROBBED + shift) + (1 - p - q) * (LOST + shift)
        for p, q in (a1, a2)
    ]
    second = sum(
        p * max(0, s + shift * (i < 2)) for i, (p, s) in enumerate(zip(turn, state, strict=True))
    )
    g1, g2 = SECOND.get(name, (second, second + SIDE))
    if name in SECOND:
        g1, g2 = max(0, g1 + shift / 2), max(0, g2 + shift / 2)
    return go_first[0], g1, go_first[1], g2


def opp_traps(size, traps, seen, keep, n=20000):
    """Hand traps left in the opponent's hand after the full combo."""
    rng, deck = random.Random(1), [1] * traps + [0] * (size - traps)
    return sum(min(keep, sum(rng.sample(deck, seen))) for _ in range(n)) / n


if __name__ == "__main__":
    print("相手\t1戦目 先攻/後攻\tサイド後 先攻/後攻\tマッチ (仮定を -10 / +10 ポイント)")
    rows = {name: estimate(name) for name in DECKS}
    for name, r in rows.items():
        lo, hi = (match(*estimate(name, d)) for d in (-0.1, 0.1))
        games = f"{r[0]:.0%}/{r[1]:.0%}\t{r[2]:.0%}/{r[3]:.0%}"
        print(f"{name}\t{games}\t{match(*r):.0%} ({lo:.0%}-{hi:.0%})")
    a = rows["アマゾネス"]
    print(f"アマゾネス (後攻を成績 0勝7敗に寄せて 15%/20%)\t{match(a[0], 0.15, a[2], 0.20):.0%}")
    print("10ポイント上げたときのマッチの伸び: 1戦目先攻 / 1戦目後攻 / サイド後先攻 / サイド後後攻")
    for name, r in rows.items():
        up = [match(*(v + 0.1 * (i == k) for i, v in enumerate(r))) for k in range(4)]
        print(f"  {name}\t" + " / ".join(f"{(u - match(*r)) * 100:+.1f}" for u in up))
    print("展開しきった相手の手札に残る手札誘発 (平均)")
    # アマゾネス: 4 other opening cards + 6 draws, 5 kept / the others: 4 other opening cards
    for name, args in {
        "アマゾネス": (39, 18, 10, 5),
        "ウィッチクラフト": (41, 9, 4, 3),
        "光と闇": (40, 12, 4, 3),
    }.items():
        print(f"  {name} {opp_traps(*args):.1f}")
