import pytest

from ocg_card_db import masters


def test_master_sizes() -> None:
    assert len(masters.CARD_TYPES) == 3
    assert len(masters.ATTRIBUTES) == 7
    assert len(masters.SPECIES) == 26
    assert len(masters.MONSTER_TYPES) == 15
    assert len(masters.SPELL_TRAP_EFFECTS) == 7
    assert len(masters.LINK_DIRECTIONS) == 8


def test_representative_values() -> None:
    assert masters.ATTRIBUTES["闇属性"] == 12
    assert masters.SPECIES["幻想魔族"] == 34
    assert masters.MONSTER_TYPES["リンク"] == 17
    assert masters.SPELL_TRAP_EFFECTS["速攻"] == 25
    assert masters.LINK_DIRECTIONS["右上"] == 9


def test_link_digit_mapping_is_inverse() -> None:
    assert masters.LINK_DIGIT_TO_DIRECTION["8"] == "上"
    assert masters.LINK_DIGIT_TO_DIRECTION["1"] == "左下"
    assert "5" not in masters.LINK_DIGIT_TO_DIRECTION


def test_lookup_known() -> None:
    assert masters.lookup("species", "ドラゴン族") == 1


def test_lookup_unknown_raises() -> None:
    with pytest.raises(masters.UnknownMasterValueError) as exc:
        masters.lookup("species", "テスト族")
    assert exc.value.table == "species"
    assert "テスト族" in str(exc.value)
