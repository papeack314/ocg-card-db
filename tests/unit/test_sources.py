"""Reverse lookup of effects that move a card (fictional cards)."""

import argparse

import pytest

from ocg_card_db.search import Card
from ocg_card_db.sources import SCORE_NAME, SCORE_PROPERTY, SCORE_THEME, find_sources, run_sources


def _monster(cid: int, name: str, text: str, **kw: object) -> Card:
    base: dict[str, object] = {
        "card_type": "モンスター",
        "attribute": "水属性",
        "race": "サイバース族",
        "level": 4,
        "atk": 1000,
        "def_": 1000,
        "monster_types": frozenset({"効果"}),
    }
    base.update(kw)
    return Card(cid, name, text=text, **base)  # type: ignore[arg-type]


def _spell(cid: int, name: str, text: str, kind: str = "通常", **kw: object) -> Card:
    return Card(cid, name, card_type="魔法", text=text, spell_trap_type=kind, **kw)  # type: ignore[arg-type]


LAGOON = _spell(10, "架空乙女の湖", "①：何もしない。", kind="永続", ruby="カクウオトメ・レイク")
RITUAL = _monster(
    11,
    "架空の大海獣",
    "①：手札のこのカードを相手に見せて発動できる。"
    "デッキから儀式モンスター以外の「カクウオトメ」カード１枚を手札に加える。",
    level=7,
    atk=2300,
    monster_types=frozenset({"儀式", "効果"}),
)
SETTER = _monster(
    12,
    "架空乙女セッター",
    "①：このカードが特殊召喚した場合に発動できる。"
    "デッキから「カクウオトメ」魔法・罠カード１枚を自分フィールドにセットする。",
    ruby="カクウオトメセッター",
)
SEARCHER = _spell(
    13,
    "架空の網",
    "①：デッキから攻撃力１０００以下のサイバース族・水属性モンスター１体を手札に加える。",
)
NAMED = _monster(
    14,
    "架空乙女ガード",
    "①：自分のEXデッキから「架空の大海獣」１体を選んで特殊召喚する。",
)
CONDITION = _monster(
    15,
    "架空の見張り",
    "①：水属性モンスターが墓地へ送られた場合に発動できる。１枚ドローする。"
    "このターン、自分は水属性モンスターしか特殊召喚できない。",
)
SELF = _monster(
    16,
    "架空の潜り手",
    "①：自分フィールドの「カクウオトメ」カード１枚を対象として発動できる。"
    "このカードを手札から特殊召喚する。",
)
EXCLUDE = _monster(
    17,
    "架空乙女リバイブ",
    "①：Lモンスター以外の自分の墓地の「カクウオトメ」モンスター１体を対象として発動できる。"
    "そのモンスターを特殊召喚する。",
    ruby="カクウオトメリバイブ",
)
MENTION = _monster(
    18,
    "架空の漁師",
    "①：デッキから「架空の大海獣」のカード名が記されたモンスター１体を手札に加える。",
)
OPPONENT = _monster(
    19,
    "架空の盗人",
    "①：相手は自身のデッキからサイバース族モンスター１体を除外できる。",
)
GENERIC = _monster(20, "架空の掘り手", "①：デッキから魔法カード１枚を手札に加える。")
CARDS = [
    LAGOON,
    RITUAL,
    SETTER,
    SEARCHER,
    NAMED,
    CONDITION,
    SELF,
    EXCLUDE,
    MENTION,
    OPPONENT,
    GENERIC,
]


def _names(target: Card) -> dict[str, tuple[str, str | None, int]]:
    return {s.card.name: (s.verb, s.zone, s.score) for s in find_sources(CARDS, target)}


def test_theme_set_and_search_reach_a_continuous_spell() -> None:
    hits = _names(LAGOON)
    assert hits["架空乙女セッター"] == ("セット", "デッキ", SCORE_THEME)
    # 「儀式モンスター以外の「カクウオトメ」カード」: the spell is in the theme (by its reading).
    assert hits["架空の大海獣"] == ("手札に加える", "デッキ", SCORE_THEME)


def test_property_phrase_checks_atk_attribute_and_type() -> None:
    small = _monster(30, "小さな乙女", "", atk=600)
    big = _monster(31, "大きな乙女", "", atk=2300)
    fire = _monster(32, "炎の乙女", "", atk=600, attribute="炎属性")
    assert _names(small)["架空の網"] == ("手札に加える", "デッキ", SCORE_PROPERTY)
    assert "架空の網" not in _names(big)
    assert "架空の網" not in _names(fire)


def test_name_reference_scores_highest() -> None:
    assert _names(RITUAL)["架空乙女ガード"] == ("特殊召喚", "EXデッキ", SCORE_NAME)


def test_a_card_excluded_by_igai_is_not_a_target_of_its_own_search() -> None:
    hits = _names(RITUAL)
    assert "架空の大海獣" not in hits  # 儀式モンスター以外
    link = _monster(
        33,
        "架空乙女リンク",
        "",
        ruby="カクウオトメリンク",
        monster_types=frozenset({"リンク", "効果"}),
        level=None,
        link=2,
    )
    assert "架空乙女リバイブ" not in _names(link)
    assert _names(_monster(34, "架空乙女ノーマル", "", ruby="カクウオトメノーマル"))[
        "架空乙女リバイブ"
    ] == ("特殊召喚", "墓地", SCORE_THEME)


def test_conditions_restrictions_self_opponent_and_generic_phrases_are_skipped() -> None:
    hits = _names(_monster(35, "架空乙女ノーマル", "", ruby="カクウオトメノーマル"))
    assert "架空の見張り" not in hits  # 「送られた場合」「しか特殊召喚できない」
    assert "架空の潜り手" not in hits  # the verb moves 「このカード」
    assert "架空の盗人" not in hits  # the opponent's card
    assert "架空の掘り手" not in _names(LAGOON)  # 「魔法カード」 alone picks every spell


def test_mention_is_checked_in_the_target_text() -> None:
    fan = _monster(36, "架空の信者", "このカードは「架空の大海獣」として扱う…", ruby=None)
    other = _monster(37, "架空の通行人", "①：何もしない。")
    assert _names(fan)["架空の漁師"][0] == "手札に加える"
    assert "架空の漁師" not in _names(other)


def test_run_sources_orders_by_score_and_filters(capsys: pytest.CaptureFixture[str]) -> None:
    normal = _monster(38, "架空乙女ノーマル", "", ruby="カクウオトメノーマル")
    caller = _monster(39, "架空の呼び手", "①：デッキから「架空乙女ノーマル」１体を手札に加える。")
    cards = [normal, caller, *CARDS]  # the caller is newer than EXCLUDE but scores higher anyway
    args = argparse.Namespace(name="架空乙女ノーマル", verb=[], theme=None, limit=50)
    assert run_sources(args, cards) == 0
    out = capsys.readouterr().out
    assert out.index("架空の呼び手") < out.index("架空乙女リバイブ")
    assert out.index("## カード名で指定") < out.index("## テーマ (「X」) で指定")
    args = argparse.Namespace(
        name="架空乙女ノーマル", verb=["手札"], theme="カクウオトメ", limit=50
    )
    run_sources(args, cards)
    out = capsys.readouterr().out
    assert "架空の呼び手" not in out and "架空乙女リバイブ" not in out
    args = argparse.Namespace(name="存在しない", verb=[], theme=None, limit=50)
    assert run_sources(args, cards) == 2
