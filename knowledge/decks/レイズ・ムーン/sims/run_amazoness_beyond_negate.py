"""2026-12-24: 後攻のアマゾネス戦 (サイド後) で、1対1交換の無効系以外の札を比べる。

run_amazoness_offmeta.py のモデルは「相手のセットを何枚止めたか」だけを勝率に
換えるので、盤面をまとめて返す札と、引いて資源で勝つ札を評価できない。
ここでは2つを足す。
  拮抗: 《拮抗勝負》。自分のターンに、場を空けたまま《スクイーズ》①2つ目・
        《シェーナ》③・《クルーシェ》③ (どれも手札から捨てて1枚引く) で探し (DIG)、
        手札にあって自分の場が空なら使う。使ったときの勝率 wE は分からないので
        振り、今の案と並ぶ値 (損益分岐) を見る。wE は、《ゲオルギアス》③などで
        通らなかったときも込みの値。自分の場が空のときに使う、1枚で返す札
        (《天下独歩の大義賊》など) の損益分岐にも読み替えられる (レポート9章)。
  プルリア: 相手が手札から特殊召喚する度に1枚引く
            (E1《戦士長》①・E5《蹴殺》①・E8《魅惑》②)。
  フワロス: 相手がデッキ・EXから特殊召喚する度に1枚引く (E3《救出劇》①と、
            最後まで通ったときの追加のEX展開 EXT 回)。G も EXT 回引く。
引いた枚数そのものには勝率を与えない (手札誘発を引く・《ラピ》③に届く分だけが
勝率に入る) ので、引く札の値は下限。引いた枚数は別に出す。
使い方: python3 run_amazoness_beyond_negate.py [試行回数]
"""

import random

import run_amazoness_offmeta as o

N = o.N
CORE = o.CORE
EXT = 2
DIG = True


class D6(o.D3):
    wE = None
    purulia = fuwalos = False
    maru = 0  # マルチャミーは1ターンに2回まで (このカード以外は1度)

    def use_engines(self):
        if not self.drol and self.engines_enabled:
            for c in ("プルリア", "フワロス"):
                if (
                    c in self.hand
                    and not self.field
                    and self.maru < 2
                    and not getattr(self, "p" + c, False)
                ):
                    self.hand.remove(c)
                    self.maru += 1
                    ok = not self.negated_by_opp()
                    setattr(self, "p" + c, True)
                    if c == "プルリア":
                        self.purulia = ok
                    else:
                        self.fuwalos = ok
        self.ss_no = getattr(self, "ss_no", 0)
        super().use_engines()

    def opp_ss(self, eligible):
        # 呼ばれる順: E1 (手札)、E3 (デッキ)、E5 (手札)、E8 (手札)
        self.ss_no += 1
        super().opp_ss(eligible)
        if (self.purulia and self.ss_no != 2) or (self.fuwalos and self.ss_no == 2):
            self.draw(eligible)

    def run(self):
        self.ss_no = 0
        s = super().run()
        if s == "S2b":
            for _ in range(EXT * (int(self.g) + int(self.fuwalos))):
                self.draw(True)
        return s

    def win(self, stage):
        w = super().win(stage)
        if self.wE is not None and DIG and not self.field and "拮抗" not in self.hand:
            for c in ("スクイーズ", "シェーナ", "クルーシェ"):
                if c in self.hand and self.lib and not (c == "スクイーズ" and self.sq_b_used):
                    self.hand.remove(c)
                    self.hand.append(self.lib.pop(0))
                    if "拮抗" in self.hand:
                        break
        self.can_ev = "拮抗" in self.hand and not self.field
        if self.wE is not None and self.can_ev:
            w = max(w, self.wE)
        return w


def evaluate(d, wE=None, backup=0.65, p_neg=0.4):
    base = o.m.make_deck(d)
    D6.wE = wE
    w = seen = rapi = ev = s2 = 0.0
    for _ in range(N):
        cards = base[:]
        random.shuffle(cards)
        x = D6(cards, True, random.random() < p_neg, random.random() < backup, True)
        s = x.resolve()
        w += x.win(s)
        seen += x.engine_draws
        rapi += x.rapi3
        ev += x.can_ev
        s2 += s in ("S2a", "S2b")
    return w / N, seen / N, rapi / N, ev / N, s2 / N


# 1月のメイン (《泡影》1) から後攻で入れ替えた形。[6] は6枚、[7] は7枚 (《死者蘇生》も抜く)
PLANS = {
    "[6] 今の案: 泡影3・しぐれ3・わらし1": {"泡影": 3, "しぐれ": 3, "わらし": 1},
    "[6] 泡影3・しぐれ2・拮抗2": {"泡影": 3, "しぐれ": 2, "拮抗": 2},
    "[6] 泡影1・しぐれ3・拮抗3": {"泡影": 1, "しぐれ": 3, "拮抗": 3},
    "[7] 泡影3・しぐれ3・わらし2": {"泡影": 3, "しぐれ": 3, "わらし": 2},
    "[7] 泡影3・しぐれ3・拮抗2": {"泡影": 3, "しぐれ": 3, "拮抗": 2},
    "[7] 泡影3・しぐれ2・拮抗3": {"泡影": 3, "しぐれ": 2, "拮抗": 3},
    "[6] 泡影3・しぐれ2・プルリア2": {"泡影": 3, "しぐれ": 2, "プルリア": 2},
    "[6] 泡影3・しぐれ2・フワロス2": {"泡影": 3, "しぐれ": 2, "フワロス": 2},
}


def ev(add, wE=None, backup=0.65):
    random.seed(1)
    return evaluate({**CORE, **add}, wE, backup)


if __name__ == "__main__":
    for backup in (0.65, 1.0):
        print(f"== 止められた後に相手が別の初動を持つ確率 {backup:.0%}")
        ref = {}
        for name, add in PLANS.items():
            r = ev(add, 0.0 if "拮抗" in add else None, backup)
            ref.setdefault(name[:3], r[0])
            line = f"{name}: "
            if "拮抗" in add:
                vals = {a: ev(add, a, backup)[0] for a in (0.3, 0.4, 0.5, 0.6)}
                lo, hi = 0.0, 1.0
                for _ in range(9):  # 同じ枚数を入れ替える無効だけの形と並ぶ wE
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if ev(add, mid, backup)[0] < ref[name[:3]] else (lo, mid)
                line += (
                    f"拮抗を使える {r[3]:.0%} / 使ったときの勝率 "
                    + "、".join(f"{a:.0%}→{b:.1%}" for a, b in vals.items())
                    + f" / 並ぶ値 {hi:.0%}"
                )
            else:
                line += (
                    f"勝率 {r[0]:.1%} / 相手ターンに引く {r[1]:.2f}枚 / ラピ③ {r[2]:.1%}"
                    f" / 2枚セットされる {r[4]:.0%}"
                )
            print(line, flush=True)
