"""2026-12-24: 後攻のアマゾネス戦 (サイド後) に、《朔夜しぐれ》《電光－雪花－》を
入れたときの比較。

モデルと仮定は run_amazoness_g_squeeze.py (レポート6.18) と run_amazoness_houyou.py
(6.21、泡影は自分の場が空のときだけ) と同じ。足したもの:
  しぐれ: 相手が特殊召喚したモンスターの効果を無効にする。モデルの《戦士長》②・
          《呪印》①・《蹴殺》②・《魅惑の舞い》③は、どれも特殊召喚した場合の効果
          なので、ヴェーラーと同じ所で止める。カード名の1ターンに1度。
          自分の場にカードがあっても使える。
  雪花  : 自分のターンに召喚し、相手のセットされた魔法・罠を発動できなくする。
          何段良くなるか (SEKKA) は分からないので幅を振る。わらし・宇宙と同じ
          TOOL (0.25段) が下限。1.0段は、2枚セットされた状態が1枚分良くなること。
          《剣聖》③で無効にされる分は run_amazoness_sekka_kensei.py。
  わらし: 《華麗なる三面鏡》①は墓地からの特殊召喚を含むので無効にできる
          (公式Q&A fid 23215)。E7 で使うと追加の展開が止まる (S2a)。
          使わずに残せば、今までどおり自分のターンに TOOL 段。
          WARASHI_E7 = False で、数えない前の値になる。
使い方: python3 run_amazoness_offmeta.py [試行回数]
"""

import random
import sys

# 試行回数を先に読む (run_amazoness_houyou は import 時に sys.argv を書き換える)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 200000
from run_amazoness_houyou import D1, RM, m  # noqa: E402

SEKKA = 0.5
WARASHI_E7 = True


class D3(D1):
    shigure_used = False

    def use(self, names):
        # E7 (《三面鏡》) だけが、《羅刹の陣》がセットされた後に ['うらら'] で呼ばれる
        if WARASHI_E7 and names == ["うらら"] and self.rasetsu_set and "わらし" in self.hand:
            self.hand.remove("わらし")
            return True
        if "ヴェーラー" in names and "しぐれ" in self.hand and not self.shigure_used:
            self.hand.remove("しぐれ")
            self.shigure_used = True
            return True
        return super().use(names)

    def win(self, stage):
        r = m.STAGE_R[stage]
        if stage.startswith("S2") and self.rasetsu_removed:
            r -= 0.5
        if self.lib:
            self.hand.append(self.lib.pop(0))
        t = min(sum(1 for c in ("わらし", "宇宙") if c in self.hand), 2)
        r -= m.TOOL * t + (SEKKA if "雪花" in self.hand else 0.0)
        r = max(0.0, r)
        w0, w1, w2 = m.WIN
        return w0 + (w1 - w0) * r if r <= 1 else w1 + (w2 - w1) * (r - 1)


def evaluate(d, backup, p_neg=0.4):
    base = m.make_deck(d)
    w = 0.0
    for _ in range(N):
        cards = base[:]
        random.shuffle(cards)
        x = D3(cards, True, random.random() < p_neg, random.random() < backup, True)
        w += x.win(x.resolve())
    return w / N


CORE = {**RM, "うらら": 2, "G": 1, "ヴェーラー": 3}
builds = {  # 1月のメイン (《泡影》1) から入れ替える。[6] は6枚、[7] は7枚 (《死者蘇生》も抜く)
    "[6] 泡影3・わらし3・宇宙1 (前の提案)": {**CORE, "泡影": 3, "わらし": 3, "宇宙": 1},
    "[6] 泡影3・しぐれ2・わらし2": {**CORE, "泡影": 3, "しぐれ": 2, "わらし": 2},
    "[6] 泡影3・しぐれ3・宇宙1": {**CORE, "泡影": 3, "しぐれ": 3, "宇宙": 1},
    "[6] 泡影3・しぐれ2・雪花2": {**CORE, "泡影": 3, "しぐれ": 2, "雪花": 2},
    "[6] 泡影3・しぐれ2・わらし1・雪花1": {**CORE, "泡影": 3, "しぐれ": 2, "わらし": 1, "雪花": 1},
    "[7] 泡影3・しぐれ2・わらし1・雪花2": {**CORE, "泡影": 3, "しぐれ": 2, "わらし": 1, "雪花": 2},
    "[7] 泡影3・しぐれ2・わらし3": {**CORE, "泡影": 3, "しぐれ": 2, "わらし": 3},
}
if __name__ == "__main__":
    for s in (0.25, 0.5, 1.0):
        SEKKA = s
        print(f"== 雪花 {s}段 (別の初動 50% / 65% / 80%)")
        for name, d in builds.items():
            if s != 0.25 and "雪花" not in d:
                continue
            r = []
            for backup in (0.5, 0.65, 0.8):
                random.seed(1)
                r.append(evaluate(d, backup))
            print(f"{name}: " + " / ".join(f"{x:.1%}" for x in r))
