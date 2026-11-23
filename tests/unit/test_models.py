import dataclasses
import re

from ocg_card_db.models import ParsedCard, content_hash


def card(**overrides: object) -> ParsedCard:
    base = ParsedCard(
        cid=1,
        name="テストカード",
        ruby="てすとかーど",
        card_type="魔法",
        text="効果",
        spell_trap_effect="通常",
        monster=None,
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]  # test helper


def test_same_content_same_hash() -> None:
    assert content_hash(card()) == content_hash(card())


def test_different_content_different_hash() -> None:
    assert content_hash(card()) != content_hash(card(text="別の効果"))


def test_hash_format() -> None:
    assert re.fullmatch(r"[0-9a-f]{64}", content_hash(card()))
