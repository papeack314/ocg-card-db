"""Master value tables. IDs match the official search form parameters.

Keep these in sync with the INSERT statements in schema.sql.
"""

from collections.abc import Mapping
from types import MappingProxyType

CARD_TYPES: Mapping[str, int] = MappingProxyType({"モンスター": 1, "魔法": 2, "罠": 3})

ATTRIBUTES: Mapping[str, int] = MappingProxyType(
    {
        "光属性": 11,
        "闇属性": 12,
        "水属性": 13,
        "炎属性": 14,
        "地属性": 15,
        "風属性": 16,
        "神属性": 17,
    }
)

SPECIES: Mapping[str, int] = MappingProxyType(
    {
        "ドラゴン族": 1,
        "アンデット族": 2,
        "悪魔族": 3,
        "炎族": 4,
        "海竜族": 5,
        "岩石族": 6,
        "機械族": 7,
        "魚族": 8,
        "恐竜族": 9,
        "昆虫族": 10,
        "獣族": 11,
        "獣戦士族": 12,
        "植物族": 13,
        "水族": 14,
        "戦士族": 15,
        "鳥獣族": 16,
        "天使族": 17,
        "魔法使い族": 18,
        "雷族": 19,
        "爬虫類族": 20,
        "サイキック族": 21,
        "幻神獣族": 22,
        "創造神族": 23,
        "幻竜族": 26,
        "サイバース族": 27,
        "幻想魔族": 34,
    }
)

MONSTER_TYPES: Mapping[str, int] = MappingProxyType(
    {
        "通常": 0,
        "効果": 1,
        "融合": 2,
        "儀式": 3,
        "トゥーン": 4,
        "スピリット": 5,
        "ユニオン": 6,
        "デュアル": 7,
        "チューナー": 8,
        "シンクロ": 9,
        "エクシーズ": 10,
        "リバース": 14,
        "ペンデュラム": 15,
        "特殊召喚": 16,
        "リンク": 17,
    }
)

SPELL_TRAP_EFFECTS: Mapping[str, int] = MappingProxyType(
    {
        "通常": 20,
        "カウンター": 21,
        "フィールド": 22,
        "装備": 23,
        "永続": 24,
        "速攻": 25,
        "儀式": 26,
    }
)

# IDs follow the numeric keypad layout, as the official "linkbtn" parameter does.
LINK_DIRECTIONS: Mapping[str, int] = MappingProxyType(
    {
        "左下": 1,
        "下": 2,
        "右下": 3,
        "左": 4,
        "右": 6,
        "左上": 7,
        "上": 8,
        "右上": 9,
    }
)

# Digits in link marker image names (e.g. "link8462") are keypad positions.
LINK_DIGIT_TO_DIRECTION: Mapping[str, str] = MappingProxyType(
    {str(v): k for k, v in LINK_DIRECTIONS.items()}
)

ALL_MASTERS: Mapping[str, Mapping[str, int]] = MappingProxyType(
    {
        "card_types": CARD_TYPES,
        "attributes": ATTRIBUTES,
        "species": SPECIES,
        "monster_types": MONSTER_TYPES,
        "spell_trap_effects": SPELL_TRAP_EFFECTS,
        "link_directions": LINK_DIRECTIONS,
    }
)


class UnknownMasterValueError(ValueError):
    """Raised when a name is not present in a master table."""

    def __init__(self, table: str, name: str) -> None:
        super().__init__(f"未知の区分値です: {table}={name!r}")
        self.table = table
        self.name = name


def lookup(table: str, name: str) -> int:
    """Return the master ID for ``name`` in ``table``, or raise UnknownMasterValueError."""
    try:
        return ALL_MASTERS[table][name]
    except KeyError:
        raise UnknownMasterValueError(table, name) from None
