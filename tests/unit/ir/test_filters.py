from typing import Any

import pytest
from pydantic import TypeAdapter

from ocg_card_db.ir.filters import CardFacts, card_matches, normalize, relation
from ocg_card_db.ir.model import Filter
from ocg_card_db.ir.repository import CardRecord

F: TypeAdapter[Filter] = TypeAdapter(Filter)


def f(data: dict[str, Any]) -> Filter:
    return F.validate_python(data)


MONSTER = {"op": "card_type", "values": ["monster"]}
ARCH_MONSTER = {"op": "and", "args": [MONSTER, {"op": "archetype", "name": "架空竜"}]}
SYNCHRO = {"op": "monster_type", "values": ["synchro"]}
FSX = {"op": "monster_type", "values": ["fusion", "synchro", "xyz"]}
LIGHT = {"op": "attribute", "values": ["光属性"]}
DARK = {"op": "attribute", "values": ["闇属性"]}
EARTH_WIND = {"op": "attribute", "values": ["地属性", "風属性"]}


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (ARCH_MONSTER, MONSTER, "always"),
        (MONSTER, ARCH_MONSTER, "possible"),
        (SYNCHRO, FSX, "always"),
        (FSX, SYNCHRO, "possible"),
        (LIGHT, DARK, "never"),
        ({"op": "attribute", "values": ["地属性"]}, EARTH_WIND, "always"),
        ({"op": "level", "min": 5, "max": 5}, {"op": "level", "max": 6}, "always"),
        ({"op": "level", "min": 7}, {"op": "level", "max": 6}, "never"),
        ({"op": "card_type", "values": ["spell"]}, LIGHT, "never"),
        ({"op": "unknown", "note": "?"}, MONSTER, "unknown"),
        (None, MONSTER, "possible"),
        (MONSTER, None, "always"),
        ({"op": "not", "arg": {"op": "name", "name": "甲"}}, MONSTER, "possible"),
        ({"op": "and", "args": [MONSTER, {"op": "not", "arg": MONSTER}]}, MONSTER, "never"),
        (
            {"op": "or", "args": [LIGHT, DARK]},
            {"op": "attribute", "values": ["光属性", "闇属性"]},
            "always",
        ),
        ({"op": "not", "arg": LIGHT}, {"op": "card_type", "values": ["spell"]}, "possible"),
    ],
)
def test_relation(a: dict[str, Any] | None, b: dict[str, Any] | None, expected: str) -> None:
    assert relation(f(a) if a else None, f(b) if b else None) == expected


def test_normalize_or_of_and() -> None:
    dnf = normalize(f({"op": "and", "args": [{"op": "or", "args": [LIGHT, DARK]}, SYNCHRO]}))
    assert len(dnf) == 2


def facts(**kwargs: Any) -> CardFacts:
    defaults: dict[str, Any] = {
        "cid": 1,
        "name": "架空竜ロード",
        "text": "",
        "pendulum_text": None,
        "content_hash": "h",
        "card_type": "monster",
        "monster_types": frozenset({"効果", "シンクロ", "チューナー"}),
        "attribute": "地属性",
        "race": "機械族",
        "level": 5,
    }
    defaults.update(kwargs)
    return CardFacts.of(CardRecord(**defaults), aliases=["別名"], archetypes=["族"])


def test_card_matches() -> None:
    card = facts()
    assert card_matches(f({"op": "and", "args": [SYNCHRO, EARTH_WIND]}), card) is True
    assert card_matches(f({"op": "level", "min": 5, "max": 5}), card) is True
    assert card_matches(f({"op": "archetype", "name": "架空竜"}), card) is True
    assert card_matches(f({"op": "archetype", "name": "族"}), card) is True
    assert card_matches(f({"op": "name", "name": "別名"}), card) is True
    assert card_matches(f({"op": "monster_type", "values": ["link"]}), card) is False
    assert card_matches(f(LIGHT), card) is False
    assert card_matches(f({"op": "state", "value": "equip_card"}), card) is None
    assert card_matches(None, card) is True
    spell = facts(
        card_type="spell",
        monster_types=frozenset(),
        attribute=None,
        race=None,
        level=None,
        spell_trap_type="速攻",
    )
    assert card_matches(f({"op": "spell_trap_type", "values": ["quick_play"]}), spell) is True
    assert card_matches(f({"op": "not", "arg": LIGHT}), spell) is True


def test_archetype_by_reading() -> None:
    from ocg_card_db.ir.filters import CardFacts
    from ocg_card_db.ir.repository import CardRecord

    rec = CardRecord(9, "架幻使 テスト", "", None, "a" * 64, "monster", ruby="カゲン　テスト")
    assert CardFacts.of(rec).in_archetype("カゲン")
    assert CardFacts.of(rec).in_archetype("架幻")
    assert not CardFacts.of(rec).in_archetype("ゲンカ")


def test_name_mentions_reads_the_quoted_name_in_the_text() -> None:
    mention = f({"op": "name_mentions", "name": "架空の女王"})
    assert card_matches(mention, facts(text="「架空の女王」を手札に加える。")) is True
    assert card_matches(mention, facts(pendulum_text="「架空の女王」1体")) is True
    assert card_matches(mention, facts(text="架空の女王を含む")) is False  # not quoted
