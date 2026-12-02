"""Card search by text and properties (fictional cards)."""

import argparse

import pytest

from ocg_card_db.public_decks import Adoption
from ocg_card_db.search import (
    Card,
    CardFilter,
    Range,
    RuleName,
    find_by_name,
    normalize_name,
    rule_names,
    run_search,
    run_show,
    search,
    split_effects,
)


def _monster(cid: int, name: str, text: str, **kw: object) -> Card:
    base: dict[str, object] = {
        "card_type": "モンスター",
        "attribute": "光属性",
        "race": "戦士族",
        "level": 4,
        "atk": 1000,
        "def_": 1000,
        "monster_types": frozenset({"効果"}),
    }
    base.update(kw)
    return Card(cid, name, text=text, **base)  # type: ignore[arg-type]


CARDS = [
    _monster(1, "架空の剣士", "①：このカードが召喚に成功した時に発動できる。１枚ドローする。"),
    _monster(
        2,
        "架空の手札誘発",
        "①：相手がモンスターの効果を発動した時、このカードを手札から捨てて発動できる。その効果を無効にする。",
        attribute="炎属性",
        race="アンデット族",
        level=3,
        monster_types=frozenset({"効果", "チューナー"}),
    ),
    _monster(
        3,
        "架空竜",
        "チューナー＋チューナー以外のモンスター１体以上\n①：このカードが特殊召喚に成功した場合に発動できる。",
        race="ドラゴン族",
        level=8,
        monster_types=frozenset({"効果", "シンクロ"}),
    ),
    Card(
        4,
        "架空の儀式",
        card_type="魔法",
        text="①：レベルの合計が８以上になるようにリリースし、儀式召喚する。",
        spell_trap_type="儀式",
    ),
]


def test_range_parse() -> None:
    assert Range.parse("5") == Range(5, 5)
    assert Range.parse("5-8") == Range(5, 8)
    assert Range.parse("7-") == Range(7, None)
    assert Range.parse("-4") == Range(None, 4)
    with pytest.raises(ValueError):
        Range.parse("abc")


def test_property_filters_combine_with_and() -> None:
    tuners = search(CARDS, CardFilter(monster_types=["チューナー"], attributes=["炎"]))
    assert [c.name for c in tuners] == ["架空の手札誘発"]
    big = search(
        CARDS, CardFilter(card_types=["monster"], level=Range.parse("5-"), races=["ドラゴン"])
    )
    assert [c.name for c in big] == ["架空竜"]
    assert [c.name for c in search(CARDS, CardFilter(extra_deck=True))] == ["架空竜"]
    assert "架空の儀式" in [c.name for c in search(CARDS, CardFilter(extra_deck=False))]
    rituals = search(CARDS, CardFilter(card_types=["spell"], spell_trap_types=["儀式"]))
    assert [c.name for c in rituals] == ["架空の儀式"]


def test_text_patterns_and_matched_lines() -> None:
    flt = CardFilter(texts=["特殊召喚", "成功した場合"], not_texts=["手札から捨てて"])
    hits = search(CARDS, flt)
    assert [c.name for c in hits] == ["架空竜"]
    assert flt.matched_lines(hits[0]) == ["①：このカードが特殊召喚に成功した場合に発動できる。"]
    assert (
        search(CARDS, CardFilter(names=["^架空の"], any_patterns=["ドロー"]))[0].name
        == "架空の剣士"
    )


def test_timing_miss_only_for_optional_when_triggers() -> None:
    assert [e.timing_miss for e in split_effects(CARDS[0].text)] == [True]  # 「時に発動できる」
    assert [e.timing_miss for e in split_effects(CARDS[1].text)] == [False]  # quick effect
    assert not any(e.timing_miss for e in split_effects(CARDS[2].text))  # 「場合」
    forced = "①：このカードが召喚に成功した時に発動する。１枚ドローする。"
    assert not split_effects(forced)[0].timing_miss
    either = "①：このカードが召喚に成功した時に発動できる（この効果は相手ターンでも発動できる）。"
    assert not split_effects(either)[0].timing_miss
    phase = "①：バトルフェイズ開始時に発動できる。相手はLPを失う。"
    assert not split_effects(phase)[0].timing_miss
    assert [c.name for c in search(CARDS, CardFilter(timing_miss=True))] == ["架空の剣士"]
    assert search(CARDS, CardFilter(not_names=["架空"])) == []


def test_split_effects_keeps_text_before_numbers() -> None:
    parts = split_effects(CARDS[2].text)
    assert [p.label for p in parts] == ["", "①"]
    assert parts[0].text.startswith("チューナー")


def test_find_by_name_suggests_close_names() -> None:
    assert find_by_name(CARDS, "架空竜")[0] is CARDS[2]
    card, close = find_by_name(CARDS, "架空")
    assert card is None
    assert len(close) == 4


def test_find_by_name_ignores_spaces_and_width() -> None:
    cards = [*CARDS, _monster(5, "架空の騎士－アルファ", "", ruby="かくうのきし－アルファ")]
    assert find_by_name(cards, "架空の 騎士-アルファ")[0] is cards[4]
    assert find_by_name(cards, "かくうのきし")[1] == ["架空の騎士－アルファ"]  # by reading
    wide = "".join(chr(ord(ch) + 0xFEE0) for ch in "No.90")  # full-width letters and digits
    assert normalize_name(wide + " ラーメン") == "No.90ラーメン"  # ー is kept


def test_name_filter_also_matches_the_reading() -> None:
    cards = [_monster(6, "燿の歌姫", "", ruby="エルフェンノーツうたひめ")]
    assert search(cards, CardFilter(names=["エルフェンノーツ"])) == cards
    assert search(cards, CardFilter(not_names=["エルフェンノーツ"])) == []


# ---------------------------------------------------------------- shown count (FR-050)


def _search_args(**kw: object) -> argparse.Namespace:
    return argparse.Namespace(**{"limit": 30, "full": False, **kw})


def _shown(out: str) -> tuple[str, int]:
    lines = out.splitlines()
    return lines[0], sum(1 for line in lines if line.startswith("- "))


@pytest.mark.parametrize("limit", [1, 3, 4, 10])
def test_search_shows_min_of_hits_and_limit(limit: int, capsys: pytest.CaptureFixture[str]) -> None:
    run_search(_search_args(limit=limit), CARDS)
    header, shown = _shown(capsys.readouterr().out)
    assert header == f"4 件 (新しい順に {min(4, limit)} 件を表示)"
    assert shown == min(4, limit)


def test_search_count_after_adoption_filter(capsys: pytest.CaptureFixture[str]) -> None:
    adoption = {1: Adoption(main=1), 2: Adoption(main=2), 3: Adoption(extra=1)}
    run_search(_search_args(limit=2, adopted=True), CARDS, adoption)
    header, shown = _shown(capsys.readouterr().out)
    assert header == "3 件 (新しい順に 2 件を表示)"
    assert shown == 2


# ---------------------------------------------------------------- rule names (FR-053)


@pytest.mark.parametrize(
    ("text", "names", "also"),
    [
        ("このカード名はルール上「架空」カードとしても扱う。", ("架空",), True),
        ("このカードはルール上「架空」カードとしても扱う。", ("架空",), True),
        ("このカード名はルール上「架空の剣士」として扱う。", ("架空の剣士",), False),
        ("このカードのカード名はルール上「架空」としても扱う。", ("架空",), True),
        (
            "このカード名はルール上「架空」カード、「幻影」カードとしても扱う。",
            ("架空", "幻影"),
            True,
        ),
        (
            "このカード名はルール上「架空」、「幻影」、「夢」カードとしても扱う。",
            ("架空", "幻影", "夢"),
            True,
        ),
    ],
)
def test_rule_names(text: str, names: tuple[str, ...], also: bool) -> None:
    card = _monster(7, "架空の何か", text + "\n①：１枚ドローする。")
    assert rule_names(card) == RuleName(names, also)


def test_rule_names_ignores_level_and_reads_pendulum_text() -> None:
    level = _monster(8, "架空の巨人", "ルール上、このカードのレベルは１２として扱う。")
    assert rule_names(level) is None
    pend = _monster(
        9, "架空の振り子", "", pendulum_text="このカード名はルール上「架空」カードとしても扱う。"
    )
    assert rule_names(pend) == RuleName(("架空",), True)


def test_rule_name_marks_in_search_and_show(capsys: pytest.CaptureFixture[str]) -> None:
    cards = [
        _monster(10, "架空の別名", "このカード名はルール上「幻影」カードとしても扱う。"),
        _monster(11, "架空の改名", "このカード名はルール上「架空の剣士」として扱う。"),
    ]
    run_search(_search_args(), cards)
    out = capsys.readouterr().out
    assert "[ルール上「幻影」カードとしても扱う]" in out
    assert "[ルール上「架空の剣士」として扱う]" in out
    run_show(argparse.Namespace(names=["架空の別名"]), cards)
    out = capsys.readouterr().out
    assert "ルール上の名前: 「幻影」カードとしても扱う" in out
    assert "## 架空の別名 (cid 10)" in out
    # not part of the name condition
    assert search(cards, CardFilter(names=["幻影"])) == []
