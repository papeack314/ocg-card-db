"""後攻のアマゾネス戦の勝率の見積もり。

手札の確率は正確 (乱数の試行)。止められる中心の札の数と、そこからの勝率は仮定 (下の定数)。
相手は1ターン目に、中心の2枚 (《救出劇》《羅刹の陣》) をセットしようとする、と単純化する。

止める数 (相手の1ターン目、最初の5枚):
  ヴェーラー・泡影: 1枚ごとに1 (《戦士長》②・《蹴殺の舞い》②のセットを止める)
  うらら (名前ごとに1)・ドロール: それぞれ STOP_SEARCH (サーチを経るルートだけを止める)
  G: STOP_G
自分のターンに使う札 (最初の6枚、名前ごとに1、上限2): わらし・宇宙・D.D.クロウ・F&V。それぞれ STOP_TOOL
残る中心の札 R = max(0, 2 - 止める数 - 自分のターンの札)。勝率は R=0,1,2 の値 (WIN) の間を直線で補う。
使い方: python3 run_amazoness_second.py [試行回数]
"""
import random, sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 400000
STOP_SEARCH = 0.5
STOP_G = 0.3
STOP_TOOL = 0.5
WIN = {'低': (0.65, 0.45, 0.00), '中': (0.75, 0.50, 0.02), '高': (0.85, 0.55, 0.05)}  # R=0,1,2。R=1・R=2 はユーザーの回答 (12-15)、R=0 は仮定

BUILDS = {
    '今・1戦目': {'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'FV': 2, '宇宙': 1},
    '新 (画像)・1戦目': {'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'ヴェーラー': 3},
    '新＋わらし2・1戦目': {'うらら': 2, 'G': 1, 'ドロール': 1, 'わらし': 2, 'ヴェーラー': 3},
    '新 (ヴェーラー2・泡影1)・1戦目': {'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'ヴェーラー': 2, '泡影': 1},
    '今・サイド後': {'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'FV': 2, '宇宙': 3, 'わらし': 3},
    '新・サイド後': {'うらら': 2, 'G': 1, 'ドロール': 1, 'ヴェーラー': 3, '宇宙': 2, 'わらし': 3, 'クロウ': 1},
}

def deck(d):
    cards = [name for name, n in d.items() for _ in range(n)]
    assert len(cards) <= 40
    return cards + ['x'] * (40 - len(cards))

def interp(r, w):
    w0, w1, w2 = w
    return w0 + (w1 - w0) * r if r <= 1 else w1 + (w2 - w1) * (r - 1)

def evaluate(d):
    cards = deck(d)
    wins = {k: 0.0 for k in WIN}
    p_setstop = p_two = 0
    for _ in range(N):
        random.shuffle(cards)
        h5, h6 = cards[:5], cards[:6]
        s = h5.count('ヴェーラー') + h5.count('泡影')
        q = min(h5.count('うらら'), 1) + min(h5.count('ドロール'), 1)
        g = min(h5.count('G'), 1)
        stop = s + STOP_SEARCH * q + STOP_G * g
        t = min(sum(1 for c in ('わらし', '宇宙', 'クロウ', 'FV') if c in h6), 2)
        r = max(0.0, 2 - stop - STOP_TOOL * t)
        for k, w in WIN.items():
            wins[k] += interp(r, w)
        p_setstop += s >= 1
        p_two += (s + q + g) >= 2
    return {k: v / N for k, v in wins.items()}, p_setstop / N, p_two / N

random.seed(1)
for name, d in BUILDS.items():
    w, ps, p2 = evaluate(d)
    print(f'{name}: セットを止める札1枚以上 {ps:.1%} / 妨害2枚以上 {p2:.1%} / 勝率 中 {w["中"]:.1%} (低 {w["低"]:.1%}〜高 {w["高"]:.1%})')
