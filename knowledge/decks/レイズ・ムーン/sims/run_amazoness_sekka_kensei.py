"""2026-12-24: 《電光－雪花－》が《アマゾネスの剣聖》③で無効にされる分を入れた比較
(後攻のアマゾネス戦、サイド後)。

run_amazoness_offmeta.py のモデルは、雪花の効き (SEKKA 段) を相手の盤面によらず
同じにしていた。《剣聖》③ (相手ターンにも使える、対象の効果モンスターの効果を
無効にする) がいると封じが切れるので、《剣聖》がいる段階では雪花の効きを0にする。
どの段階にいるかは仮定:
  A: 追加の展開まで通った S2b だけ
  B: 2枚ともセットされた S2a・S2b
《剣聖》③を使わせる (おとりになる) 価値は入れていない。
使い方: python3 run_amazoness_sekka_kensei.py [試行回数]
"""

import random

import run_amazoness_offmeta as o

N = o.N
CORE = o.CORE
stage_count = {}


class D5(o.D3):
    blocked = ()

    def win(self, stage):
        stage_count[stage] = stage_count.get(stage, 0) + 1
        if stage in self.blocked and "雪花" in self.hand + self.lib[:1]:
            keep, o.SEKKA = o.SEKKA, 0.0
            try:
                return super().win(stage)
            finally:
                o.SEKKA = keep
        return super().win(stage)


def evaluate(d, blocked, backup=0.65, p_neg=0.4):
    base = o.m.make_deck(d)
    D5.blocked = blocked
    w = 0.0
    for _ in range(N):
        cards = base[:]
        random.shuffle(cards)
        x = D5(cards, True, random.random() < p_neg, random.random() < backup, True)
        w += x.win(x.resolve())
    return w / N


if __name__ == "__main__":
    print("== 雪花なし (別の初動65%)")
    for name, add in (
        ("泡影3・しぐれ2・わらし2", {"泡影": 3, "しぐれ": 2, "わらし": 2}),
        ("泡影3・しぐれ3・わらし1", {"泡影": 3, "しぐれ": 3, "わらし": 1}),
        ("泡影3・しぐれ3・宇宙1", {"泡影": 3, "しぐれ": 3, "宇宙": 1}),
        ("泡影3・しぐれ2 (残り2枚は数えない札)", {"泡影": 3, "しぐれ": 2}),
    ):
        random.seed(1)
        stage_count.clear()
        v = evaluate({**CORE, **add}, ())
        print(
            f"{name}: {v:.1%}  "
            + " ".join(f"{k}:{n / N:.0%}" for k, n in sorted(stage_count.items()))
        )
    print("== 泡影3・しぐれ2・雪花2")
    d = {**CORE, "泡影": 3, "しぐれ": 2, "雪花": 2}
    for s in (0.25, 0.5, 1.0):
        o.SEKKA = s
        r = []
        for blocked in ((), ("S2b",), ("S2a", "S2b")):
            random.seed(1)
            r.append(evaluate(d, blocked))
        print(f"雪花 {s}段: 剣聖なし {r[0]:.1%} / A {r[1]:.1%} / B {r[2]:.1%}")
