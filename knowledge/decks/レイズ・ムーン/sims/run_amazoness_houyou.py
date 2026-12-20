"""6.21: 後攻のアマゾネス戦のシミュレーション (run_amazoness_g_squeeze.py) に《無限泡影》を足す。泡影は自分の場にカードがないときだけ手札から使える。"""
import sys, random
sys.argv = ['x', '200000']
sys.path.insert(0, __import__('os').path.dirname(__file__))
import run_amazoness_g_squeeze as m

class D1(m.Duel):
    """泡影は自分の場にカードがないときだけ手札から使える。引いたレイズ・ムーンは今までどおり出す。"""
    def use(self, names):
        for n in names:
            if n == '泡影' and self.field:
                continue
            if n in self.hand:
                self.hand.remove(n)
                return True
        return False

class D2(D1):
    """泡影を持ち、ヴェーラーを持たないときは、引いたレイズ・ムーンを出さずに泡影を残す。"""
    def on_draw(self, c):
        if '泡影' in self.hand and 'ヴェーラー' not in self.hand and c in m.RM_SS:
            return
        super().on_draw(c)

def evaluate(cls, d, backup, p_neg=0.4, N=200000):
    base = m.make_deck(d); w = 0.0
    for _ in range(N):
        cards = base[:]; random.shuffle(cards)
        ou = random.random() < p_neg; br = random.random() < backup
        x = cls(cards[:], True, ou, br, True); s = x.resolve(); w += x.win(s)
    return w / N

RM = m.RM
base = {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'ヴェーラー': 3, 'わらし': 3, '宇宙': 2}
builds = {
  '誘発型・後攻サイド後 (わらし3・宇宙2)': base,
  '+泡影3 (ニビルなど3枚と替える)': {**base, '泡影': 3},
  '+泡影2 (宇宙2と替える)': {**{k: v for k, v in base.items() if k != '宇宙'}, '泡影': 2},
}
if __name__ == '__main__':
    random.seed(1)
    for backup in (0.65, 0.5, 0.8):
        print('== 相手のうらら40%・別の道', backup)
        for name, d in builds.items():
            print(f"{name}: 場の条件あり {evaluate(D1, d, backup):.1%} / 泡影を残す {evaluate(D2, d, backup):.1%}")
