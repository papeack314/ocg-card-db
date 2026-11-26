"""``ir show``: readable effect IR (fictional cards)."""

import argparse

import pytest

from ocg_card_db.ir.show import card_lines, run_show
from tests.unit.ir.scenario import cid_of, index, repository


def test_card_lines_show_materials_events_and_actions() -> None:
    lines = "\n".join(card_lines(index(), cid_of("架空騎士")))
    assert "素材 (synchro)" in lines
    assert "効果1: 誘発効果" in lines
    assert "きっかけ: S召喚した 〈このカード〉" in lines
    assert "手札に加える" in lines


def test_restrictions_and_conditions_are_shown() -> None:
    lines = "\n".join(card_lines(index(), cid_of("架空学都")))
    assert "条件: cards_exist" in lines
    assert "「架空」カード" in lines


def test_unknown_card_suggests_close_names(capsys: pytest.CaptureFixture[str]) -> None:
    args = argparse.Namespace(card=["架空"], text=False, json=False)
    assert run_show(args, repository()) == 2
    assert "候補" in capsys.readouterr().err
