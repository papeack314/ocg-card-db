from pathlib import Path

import pytest

from ocg_card_db.ir.pilot import PilotError, PilotSet, load_pilot, resolve
from ocg_card_db.ir.repository import CardRecord


def rec(cid: int, name: str, text: str = "", ptext: str | None = None) -> CardRecord:
    return CardRecord(cid, name, text, ptext, "h" * 64, "monster")


CARDS = [
    rec(1, "架空竜ロード"),
    rec(2, "支援の札", "「架空竜」モンスター１体を手札に加える。"),
    rec(3, "振り子の札", "", "「架空竜の長」を特殊召喚する。"),
    rec(4, "無関係の札", "架空竜という言葉はかっこの外にある。"),
    rec(5, "死者の復活"),
]


def test_resolve_themes_names_and_missing() -> None:
    pilot = PilotSet(
        themes=["架空竜", "存在しないテーマ"], cards=["死者の復活"], generic_cards=["幻"]
    )
    result = resolve(pilot, CARDS)
    assert result.cids == (1, 2, 3, 5)
    assert result.by_theme["架空竜"] == (1, 2, 3)
    assert result.unresolved == ("テーマ: 存在しないテーマ", "カード: 幻")


def test_load_pilot(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text("themes: [甲]\ncards: [乙]\ngeneric_cards: []\n", encoding="utf-8")
    assert load_pilot(path) == PilotSet(themes=["甲"], cards=["乙"])


def test_load_pilot_rejects_unknown_keys(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text("theme: [甲]\n", encoding="utf-8")
    with pytest.raises(PilotError):
        load_pilot(path)
    with pytest.raises(PilotError):
        load_pilot(tmp_path / "missing.yaml")
