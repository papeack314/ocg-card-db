"""後攻のアマゾネス戦: 相手の1ターン目に、G・スクイーズで引いて妨害を引くまでを追うシミュレーション。

相手の流れ (ユーザー、12-15): 戦士長 → 救出劇 → 呪印 → 蹴殺 → 三面鏡 → 魅惑の舞い。原文から次の順に置いた。
  E1  《戦士長》①を発動 (手札から特殊召喚)
  E2  《戦士長》② (デッキから《救出劇》をセット)        ← ヴェーラー・泡影で止まる (S0)
  E3  《救出劇》① (デッキから《呪印》を特殊召喚し、《戦士長》を手札に戻す) ← うららで止まる (S1)
  E4  《呪印》① (デッキから《蹴殺》をサーチ)            ← ヴェーラー・泡影・うらら・ノーモアベットで止まる (S1)
  E5  《蹴殺》① (手札から特殊召喚)
  E6  《蹴殺》② (デッキから《羅刹の陣》をセット)        ← ヴェーラー・泡影で止まる (S1)
  E7  《三面鏡》① (デッキから《魅惑の舞い》をサーチ)    ← うららで止まる (追加の展開なし: S2a)
  E8  《魅惑の舞い》② (自分のモンスターを手札に戻し、特殊召喚)
  E9  《魅惑の舞い》③ (「ハーピィ・レディ」の魔法・罠をサーチ) ← ヴェーラー・泡影・うららで止まる (S2a)
  終わり  ここまで通ると S2b

こちらが引く機会 (公式Q&A):
  G: 相手が特殊召喚する度に1枚 (E1、E3、E5、E8)。E3は同じ処理の中で手札に戻すが続くので、引いたレイズ・ムーンの①は使えない。
  スクイーズ1つ目: 相手がドロー以外で手札に加える度に、そのチェーンブロックの処理後に1枚 (E3、E4、E7、E8、E9)。
  スクイーズ2つ目: すぐに1枚。
  引いたレイズ・ムーン (①が使えるとき): シエロ (③で1枚、1ターンに1度)、ラピ (②で1枚)、キャロル (③で1枚) を出す。シェーナは体だけ数える。
    クルーシェは、《羅刹の陣》がセットされた後に引いたときだけ出して、②で《羅刹の陣》をデッキの下へ戻す (その場でセットされた
    速攻魔法なので、相手はチェーンできない)。
  《ラピ》③ (ラピとレベル7がもう1体いるとき): E4の前にレイズ・ムーン2体ならノーモアベット (サーチを「1枚ドロー」に書き換えて
    S1。X素材のドローで1枚)。間に合わなければ、相手ターンの終わりに《ジャックポット》で《羅刹の陣》を戻す。
  ドロール: G・スクイーズが働いていなければE4の後 (以後のサーチを止めて S2a)、働いていればE7の後に使う。お互いに引けなくなる。

結果の勝率: 残る中心の札 R を S0=0、S1=1、S2a=1.5、S2b=2 とし、《羅刹の陣》を戻したら -0.5、自分のターンに使う札 (わらし・宇宙・
  D.D.クロウ・F&V、最後の手札＋通常のドロー1枚、名前ごとに1、上限2) 1枚ごとに -TOOL。勝率は R=0,1,2 で 65%・50%・2% の間を直線で補う
  (ユーザーの回答: S1 は五分五分、S2b はほぼ負け、S0 はほぼ動けていないのでドロールかGが通らない限り勝てることが多い)。
止められた後に相手が別の道で1段進める確率 (backup) と、相手のうららでG・スクイーズが無効になる確率 (p_neg) は仮定。
各手札を、G・スクイーズを使う場合と使わない場合の両方で処理して差を見る。
使い方: python3 run_amazoness_g_squeeze.py [試行回数] [構築名 ...]
"""
import random, sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 200000
WIN = (0.65, 0.50, 0.02)   # S0・S1・S2b (12-15 のユーザーの回答から)
TOOL = 0.25     # 自分のターンに使う札1枚で良くなる段 (仮定。今の構築の0勝5敗に合わせて0.5から下げた)
STAGE_R = {'S0': 0.0, 'S1': 1.0, 'S2a': 1.5, 'S2b': 2.0}
RM_SS = ('シエロ', 'シェーナ', 'ラピ', 'キャロル')
LV7 = ('シエロ', 'シェーナ', 'ラピ', 'キャロル', 'クルーシェ')

RM = {'シエロ': 3, 'シェーナ': 3, 'クルーシェ': 3, 'ラピ': 3, 'キャロル': 3, 'スクイーズ': 3}
BUILDS = {
    '今・1戦目': {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'FV': 2, '宇宙': 1},
    '新 (画像)・1戦目': {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'ヴェーラー': 3},
    '新＋わらし2・1戦目': {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'わらし': 2, 'ヴェーラー': 3},
    '今・サイド後': {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'ニビル': 2, 'FV': 2, '宇宙': 3, 'わらし': 3},
    '新・サイド後': {**RM, 'うらら': 2, 'G': 1, 'ドロール': 1, 'ヴェーラー': 3, '宇宙': 2, 'わらし': 3, 'クロウ': 1},
}


def make_deck(d):
    cards = [k for k, n in d.items() for _ in range(n)]
    assert len(cards) <= 40
    return cards + ['x'] * (40 - len(cards))


class Duel:
    def __init__(self, cards, allow_a, opp_urara, backup_roll, engines_enabled=True):
        self.hand = cards[:5]
        self.lib = cards[5:]
        self.field = []
        self.allow_a = allow_a
        self.opp_urara = opp_urara                 # 相手がうららで最初のG・スクイーズを無効にする
        self.backup_roll = backup_roll             # 止められた後に、相手が別の道で1段進めるか
        self.engines_enabled = engines_enabled
        self.g = self.sq_a = False
        self.sq_a_used = self.sq_b_used = False
        self.drol = False
        self.shiero3 = False
        self.rapi3 = False
        self.rasetsu_set = self.rasetsu_removed = False
        self.engine_draws = 0
        self.had_engine = ('G' in self.hand) or ('スクイーズ' in self.hand)

    # --- 引く ---
    def draw(self, eligible):
        if self.drol or not self.lib:
            return
        c = self.lib.pop(0)
        self.hand.append(c)
        self.engine_draws += 1
        if eligible:
            self.on_draw(c)

    def on_draw(self, c):
        if c in RM_SS:
            self.hand.remove(c)
            self.field.append(c)
            if c in ('ラピ', 'キャロル'):
                self.draw(True)
            elif c == 'シエロ' and not self.shiero3:
                self.shiero3 = True
                self.draw(True)
        elif c == 'クルーシェ' and self.rasetsu_set and not self.rasetsu_removed:
            self.hand.remove(c)
            self.field.append(c)
            self.rasetsu_removed = True

    def negated_by_opp(self):
        if self.opp_urara:
            self.opp_urara = False
            return True
        return False

    def use_engines(self):
        if self.drol or not self.engines_enabled:
            return
        if 'G' in self.hand and not self.g:
            self.hand.remove('G')
            self.g = not self.negated_by_opp()
        while 'スクイーズ' in self.hand:
            if self.allow_a and not self.sq_a_used:
                self.hand.remove('スクイーズ')
                self.sq_a_used = True
                self.sq_a = not self.negated_by_opp()
            elif not self.sq_b_used:
                self.hand.remove('スクイーズ')
                self.sq_b_used = True
                if not self.negated_by_opp():
                    self.draw(True)
            else:
                break

    # --- 相手の行動ごとの引く処理 ---
    def opp_ss(self, eligible):
        if self.g:
            self.draw(eligible)

    def opp_add(self):
        if self.sq_a:
            self.draw(True)

    def use(self, names):
        for n in names:
            if n in self.hand:
                self.hand.remove(n)
                return True
        return False

    def lv7_pair_with_rapi(self, rm_only):
        if 'ラピ' not in self.field:
            return False
        others = list(self.field)
        others.remove('ラピ')
        pool = [c for c in others if c in LV7] if rm_only else others
        return len(pool) >= 1

    def engines_on(self):
        return (self.g or self.sq_a) and not self.drol

    # --- 相手の1ターン目 ---
    def run(self):
        self.use_engines()                                   # E1
        self.opp_ss(True)
        self.use_engines()                                   # E2
        if self.use(['ヴェーラー', '泡影']):
            return 'S0'
        self.use_engines()                                   # E3
        if self.use(['うらら']):
            return 'S1'
        self.opp_ss(False)
        self.opp_add()
        self.use_engines()                                   # E4
        if not self.rapi3 and self.lv7_pair_with_rapi(True):
            self.rapi3 = True                                # ノーモアベットで書き換え
            self.field = []
            self.draw(True)
            return 'S1'
        if self.use(['ヴェーラー', '泡影', 'うらら']):
            return 'S1'
        self.opp_add()
        if 'ドロール' in self.hand and not self.engines_on():
            self.hand.remove('ドロール')
            self.drol = True
        self.use_engines()                                   # E5
        self.opp_ss(True)
        self.use_engines()                                   # E6
        if self.use(['ヴェーラー', '泡影']):
            return 'S1'
        self.rasetsu_set = True
        ext_stopped = self.drol
        if not ext_stopped:
            self.use_engines()                               # E7
            if self.use(['うらら']):
                ext_stopped = True
            else:
                self.opp_add()
                if 'ドロール' in self.hand:
                    self.hand.remove('ドロール')
                    self.drol = True
                    ext_stopped = True
                else:
                    self.use_engines()                       # E8
                    self.opp_add()
                    self.opp_ss(True)
                    self.use_engines()                       # E9
                    if self.use(['ヴェーラー', '泡影', 'うらら']):
                        ext_stopped = True
                    else:
                        self.opp_add()
        self.use_engines()                                   # 終わり
        if not self.rasetsu_removed and not self.rapi3 and self.lv7_pair_with_rapi(False):
            self.rapi3 = True                                # ジャックポットで《羅刹の陣》を戻す
            self.rasetsu_removed = True
        return 'S2a' if ext_stopped else 'S2b'

    def resolve(self):
        s = self.run()
        if s in ('S0', 'S1') and self.backup_roll:
            if not self.use(['ヴェーラー', '泡影', 'うらら']):
                s = {'S0': 'S1', 'S1': 'S2a'}[s]
        return s

    def win(self, stage):
        r = STAGE_R[stage]
        if stage.startswith('S2') and self.rasetsu_removed:
            r -= 0.5
        if self.lib:
            self.hand.append(self.lib.pop(0))                # 自分のターンの通常のドロー
        t = min(sum(1 for c in ('わらし', '宇宙', 'クロウ', 'FV') if c in self.hand), 2)
        r = max(0.0, r - TOOL * t)
        w0, w1, w2 = WIN
        return w0 + (w1 - w0) * r if r <= 1 else w1 + (w2 - w1) * (r - 1)


def evaluate(d, allow_a=True, p_neg=0.0, backup=0.0):
    base = make_deck(d)
    n_all = n_eng = 0
    w_on = w_off = w_on_eng = w_off_eng = 0.0
    st_on, st_off = {}, {}
    for _ in range(N):
        cards = base[:]
        random.shuffle(cards)
        ou = random.random() < p_neg
        br = random.random() < backup
        on = Duel(cards[:], allow_a, ou, br, True)
        s_on = on.resolve(); x_on = on.win(s_on)
        off = Duel(cards[:], allow_a, ou, br, False)
        s_off = off.resolve(); x_off = off.win(s_off)
        n_all += 1; w_on += x_on; w_off += x_off
        if on.had_engine:
            n_eng += 1; w_on_eng += x_on; w_off_eng += x_off
            st_on[s_on] = st_on.get(s_on, 0) + 1
            st_off[s_off] = st_off.get(s_off, 0) + 1
    fmt = lambda st: ' '.join(f"{s}:{st.get(s, 0) / max(n_eng, 1):.0%}" for s in ('S0', 'S1', 'S2a', 'S2b'))
    return dict(win=w_on / n_all, win_off=w_off / n_all, p_eng=n_eng / n_all,
                eng_on=w_on_eng / max(n_eng, 1), eng_off=w_off_eng / max(n_eng, 1),
                st_on=fmt(st_on), st_off=fmt(st_off))


if __name__ == '__main__':
    random.seed(1)
    cases = [(True, 0.4, 0.65, 'スクイーズ1つ目あり・相手のうらら40%・別の道65% (中央)'),
             (True, 0.4, 0.5, 'スクイーズ1つ目あり・相手のうらら40%・別の道50%'),
             (True, 0.4, 0.8, 'スクイーズ1つ目あり・相手のうらら40%・別の道80%'),
             (False, 0.4, 0.65, 'スクイーズは2つ目だけ・相手のうらら40%・別の道65%')]
    names = sys.argv[2:] or list(BUILDS)
    for allow_a, p_neg, backup, label in cases:
        print('==', label)
        for name in names:
            o = evaluate(BUILDS[name], allow_a, p_neg, backup)
            print(f"{name}: 勝率 {o['win']:.1%} (G・スクイーズを使わない {o['win_off']:.1%}) | "
                  f"G・スクイーズのある手札 {o['p_eng']:.0%}: {o['eng_on']:.1%} (使わない {o['eng_off']:.1%}) "
                  f"[使う {o['st_on']}] [使わない {o['st_off']}]")
