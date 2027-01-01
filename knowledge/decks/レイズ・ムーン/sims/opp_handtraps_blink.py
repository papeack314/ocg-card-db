"""相手の公開デッキの手札誘発から、《死者蘇生》→《瞬き》の得を見積もる (2026-12-29)。

取り込んだ公開デッキ (public_decks) のメインから、こちらの先攻1ターン目に相手が使える
モンスター効果の札を数え、相手の手札 (後攻なので5枚) に入る確率を超幾何分布で出す。
場面ごとのノーモアベットの成立確率の差は nomobe_mc_tw.py (各100万回) の値を使う。

- 止める札 (うらら扱い): うらら・ヴェーラー・わらし・うさぎ・《調和ノ天救竜》。
  1枚でもあれば、最初に使われる。
- 止めない札 (G 扱い): G・フワロス・プルリア。テーマの札 (グリフォー①・ローズパメラ①・エーデル①・
  ジャベリンビートル①・《増殖するクリボー》①) は別に数え、「テーマも」の列だけに入れる。
- 数えない札: 泡影・《聖王の粉砕》・《霊王の波動》 (罠なので瞬きの条件にならない。
  両方の形で同じに扱う)、ニビル (2体では発動しない)、ドロール (2027-01-01 から禁止)。
- 相手は持っている札を必ず使うとする。

使い方 (リポジトリのルートで。.env の DATABASE_URL を読む):
  uv run python knowledge/decks/レイズ・ムーン/sims/opp_handtraps_blink.py \
      アマゾネス 光と闇 ウィッチクラフト
引数は public_decks.category_label に当てる正規表現。
"""

import os
import sys
from math import comb

import psycopg
from dotenv import find_dotenv, load_dotenv

STOP = ["灰流うらら", "エフェクト・ヴェーラー", "屋敷わらし", "幽鬼うさぎ", "調和ノ天救竜"]
GO = ["増殖するG", "マルチャミー・フワロス", "マルチャミー・プルリア"]
THEME = [
    "グリフォー",
    "聖王女ローズパメラ",
    "ウィッチクラフト・エーデル",
    "盟約のジャベリンビートル",
    "増殖するクリボー！",  # noqa: RUF001
]
NOT_MONSTER = ["無限泡影", "聖王の粉砕", "霊王の波動"]
# 相手の型: 公開デッキに登録されたカテゴリで選ぶ (SQL の条件)
GROUPS = {
    "アマゾネス": "categories @> array['アマゾネス']",
    "光と闇・ブラマジ型": "categories @> array['光と闇の儀式', 'ブラック・マジシャン']"
    " and not categories && array['巳剣', '道化の一座']",
    "光と闇・巳剣型": "categories @> array['光と闇の儀式', '巳剣']",
    "ウィッチクラフト・マギストス": "categories && array['ウィッチクラフト', 'マギストス']"
    " and not categories @> array['光と闇の儀式']",
}
# 場面ごとのノーモアベットの成立確率 (%)。nomobe_mc_tw.py、各100万回 (2026-12-29)。
# 2種 = 《死者蘇生》2種・瞬き0、1種 = 通常魔法の《死者蘇生》→ 瞬き1、0 = 2種とも瞬き。
NMB = {
    "2種": {"none": 90.82, "urara": 77.16, "G": 90.82},
    "1種": {"none": 89.43, "urara": 79.69, "G": 92.17},
    "0": {"none": 87.63, "urara": 81.32, "G": 92.95},
}


def p_cases(deck: int, stop: int, go: int, hand: int = 5) -> tuple[float, float, float]:
    """(使わない, 止める札を使う, 止めない札だけ使う) の確率。"""
    total = comb(deck, hand)
    p_none = comb(deck - stop - go, hand) / total
    p_stop = 1 - comb(deck - stop, hand) / total
    return p_none, p_stop, 1 - p_none - p_stop


def expected(deck: int, stop: int, go: int) -> list[float]:
    """[使わない, 止める, 止めないだけ, ノーモアベット (2種, 1種, 0)]。"""
    p0, ps, pg = p_cases(deck, stop, go)
    nmb = [p0 * v["none"] + ps * v["urara"] + pg * v["G"] for v in NMB.values()]
    return [p0 * 100, ps * 100, pg * 100, *nmb]


def fmt(v: list[float]) -> str:
    return "\t".join(f"{x:.1f}" for x in v)


def main() -> None:
    load_dotenv(find_dotenv(usecwd=True), override=False)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        for label in sys.argv[1:] or list(GROUPS):
            where = GROUPS[label]
            decks = conn.execute(
                f"select cgid, dno, name from public_decks where {where}"
            ).fetchall()
            print(f"== {label} ({len(decks)}件)")
            cols = "なし\t止める\t止めない\t2種\t1種\t0"
            print(f"デッキ\t枚数\t止める\tG類\tテーマ\t罠\t| {cols}\t| テーマも: {cols}")
            acc = [0.0] * 12
            for cgid, dno, name in decks:
                rows = conn.execute(
                    "select c.name, pc.count from public_deck_cards pc"
                    " left join cards c using (cid)"
                    " where pc.cgid = %s and pc.dno = %s and pc.section = 'main'",
                    (cgid, dno),
                ).fetchall()  # ローカルDBにないカード (name が None) も枚数には数える
                deck = sum(n for _, n in rows)
                stop = sum(n for k, n in rows if k in STOP)
                go = sum(n for k, n in rows if k in GO)
                theme = sum(n for k, n in rows if k in THEME)
                other = sum(n for k, n in rows if k in NOT_MONSTER)
                a, b = expected(deck, stop, go), expected(deck, stop, go + theme)
                acc = [x + y for x, y in zip(acc, a + b, strict=True)]
                print(
                    f"{name[:14]}\t{deck}\t{stop}\t{go}\t{theme}\t{other}\t| {fmt(a)}\t| {fmt(b)}"
                )
            m = [x / len(decks) for x in acc]
            print(f"平均\t\t\t\t\t\t| {fmt(m[:6])}\t| {fmt(m[6:])}")


if __name__ == "__main__":
    main()
