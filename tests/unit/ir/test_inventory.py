"""Inventory of expression types over card texts (spec FR-050). Texts are short fictional ones."""

import json
from pathlib import Path

import pytest

from ocg_card_db.ir.inventory import (
    Catalog,
    CatalogError,
    Pattern,
    inventory,
    match_sentence,
    normalize_fragment,
    sentences,
    write_report,
)
from ocg_card_db.ir.repository import CardRecord

CATALOG = Catalog(
    version=1,
    patterns=(
        Pattern("special_summon", "特殊召喚する", "field", "Action.verb=special_summon"),
        Pattern("from_gy", "墓地から", "field", "Action.from_zones=gy"),
        Pattern("draw", "[Ｎ]枚ドローする", "field", "Action.verb=draw"),
        Pattern("can_activate", "発動できる", "glue", ""),
        Pattern("duration_in_turns", "ターンで数えて[Ｎ]ターン", "tag", "Restriction.duration"),
    ),
)


def card(cid: int, text: str, pendulum: str | None = None) -> CardRecord:
    return CardRecord(cid, f"架空{cid}", text, pendulum, "h" * 64, "monster")


def test_sentences_split_effects_and_options() -> None:
    found = sentences(card(1, "①：墓地から特殊召喚する。\n●２枚ドローする。", "①：発動できる。"))
    assert [(s.source, s.text) for s in found] == [
        ("text", "墓地から特殊召喚する。"),
        ("text", "２枚ドローする。"),
        ("pendulum_text", "発動できる。"),
    ]


def test_normalize_fragment_hides_names_and_numbers() -> None:
    assert normalize_fragment("「架空竜」を３体") == "「X」をＮ体"
    assert normalize_fragment("「「架空」の剣」") == "「X」"
    assert normalize_fragment("ＬＰを１０００払い、Ｓ召喚する") == "LPをＮ払い、S召喚する"


def test_match_sentence_finds_several_types_and_the_rest() -> None:
    names, rest = match_sentence("墓地から特殊召喚し、２枚ドローする。", CATALOG)
    assert names == ["from_gy", "draw"]
    assert rest == ["特殊召喚し"]  # 「特殊召喚し」 is not 「特殊召喚する」
    names, rest = match_sentence("墓地から特殊召喚する。", CATALOG)
    assert names == ["special_summon", "from_gy"]
    assert rest == []


def test_inventory_counts_cards_and_unmatched_sentences() -> None:
    cards = [
        card(1, "①：墓地から特殊召喚する。"),
        card(2, "①：墓地から特殊召喚する。\n②：相手は攻撃宣言できない。"),
        card(3, "①：相手ターンで数えて２ターンの間、墓地から特殊召喚する。"),
    ]
    result = inventory(cards, CATALOG)
    assert result.cards_by_pattern["from_gy"] == {1, 2, 3}
    assert result.cards_by_pattern["duration_in_turns"] == {3}
    assert result.sentences == 4
    assert result.unmatched == 2  # 「相手は攻撃宣言できない」 and 「相手の間」 are left over
    top = result.top_fragments(10)
    assert top[0].fragment == "相手は攻撃宣言できない"
    assert top[0].cards == 1


def test_short_rest_does_not_count_as_unmatched() -> None:
    result = inventory([card(1, "①：その墓地から特殊召喚する。")], CATALOG)
    assert result.unmatched == 0  # 「その」 alone is too short to be a missing type


def test_card_patterns_for_affected_cards() -> None:
    result = inventory([card(1, "①：墓地から特殊召喚する。墓地から特殊召喚する。")], CATALOG)
    assert result.card_patterns[1] == {"special_summon": 2, "from_gy": 2}


def test_report_holds_no_card_text_in_the_summary(tmp_path: Path) -> None:
    result = inventory([card(1, "①：墓地から特殊召喚する。\n②：相手は攻撃宣言できない。")], CATALOG)
    summary, details = write_report(result, CATALOG, tmp_path)
    data = json.loads(summary.read_text(encoding="utf-8"))
    assert data["patterns"]["from_gy"]["cards"] == 1
    assert "相手は攻撃宣言できない" not in summary.read_text(encoding="utf-8")
    assert "相手は攻撃宣言できない" in details.read_text(encoding="utf-8")


def test_catalog_load_rejects_bad_entries(tmp_path: Path) -> None:
    path = tmp_path / "catalog.yaml"
    path.write_text("version: 1\npatterns:\n  - {name: a, regex: '(', kind: field}\n")
    with pytest.raises(CatalogError):
        Catalog.load(path)
    path.write_text("version: 1\npatterns:\n  - {name: a, regex: x, kind: other}\n")
    with pytest.raises(CatalogError):
        Catalog.load(path)
    path.write_text(
        "version: 1\npatterns:\n"
        "  - {name: a, regex: x, kind: tag, tag: t}\n"
        "  - {name: a, regex: y, kind: tag, tag: t}\n"
    )
    with pytest.raises(CatalogError, match="重複"):
        Catalog.load(path)
    path.write_text("version: 1\npatterns:\n  - {name: a, regex: x, kind: tag}\n")
    with pytest.raises(CatalogError, match="tag"):
        Catalog.load(path)


def test_bundled_catalog_loads() -> None:
    catalog = Catalog.load()
    assert catalog.version >= 1
    kinds = {p.kind for p in catalog.patterns}
    assert kinds == {"field", "tag", "glue"}
    names, _ = match_sentence("自分の墓地からモンスター１体を特殊召喚する。", catalog)
    assert "special_summon" in names


def test_tags_from_v2_upgrade_are_in_the_catalog() -> None:
    from ocg_card_db.ir import model

    produced = {tag for tag, _ in model._TAG_KEYS.values()} | set(model._REMOVED_VERBS.values())
    produced |= {
        "activator",
        "choice_mode",
        "frequency_per_phase",
        "frequency_per_attack",
        "repeat_lock",
        "stat_multiply",
        "stat_swap",
        "battle_timing_point",
        "battle_scope",
        "quantity_detail",
        "zone_spot",
        "set_timing",
    }
    assert produced <= Catalog.load().tags


def test_prompt_lists_exactly_the_catalog_tags() -> None:
    import re

    from ocg_card_db.ir.extractor import load_template

    template = load_template()
    section = template.split("## Tags (`annotations`)")[1].split("## When")[0]
    listed = {
        name
        for line in section.splitlines()
        if line.startswith(("- `", "  `"))
        for name in re.findall(r"`(\w+)`", line.split(":")[0])
    }
    assert listed == Catalog.load().tags


def test_old_life_point_wording_reads_as_lp() -> None:
    assert normalize_fragment("５００ライフポイントを払う") == "ＮLPを払う"
    assert (
        normalize_fragment("相手ライフに１０００ポイントのダメージ")
        == "相手LPにＮポイントのダメージ"
    )
    catalog = Catalog.load()
    for text in (
        "自分のライフポイントが４０００以下の場合。",
        "５００ライフポイントを払わなければならない。",
    ):
        names, rest = match_sentence(text, catalog)
        assert rest == [], (text, names, rest)
