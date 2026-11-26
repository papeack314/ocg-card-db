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


def test_choices_and_procedures_show_all_parts() -> None:
    from ocg_card_db.ir.model import CardEffectIR
    from ocg_card_db.ir.query import IRIndex
    from ocg_card_db.ir.repository import InMemoryIRRepository
    from tests.unit.ir.scenario import monster

    card = monster(1, "選ぶ札", {"効果", "エクシーズ"}, "光属性", "天使族", rank=7)
    ir = CardEffectIR.model_validate(
        {
            "cid": 1,
            "source_hash": "h" * 64,
            "summon": {
                "normal_summonable": False,
                "alt_procedures": [
                    {"method": "xyz_overlay", "overlay_on": {"op": "rank", "min": 5, "max": 6}},
                    {"costs": [{"verb": "release", "object": {"ref": "self"}}]},
                ],
            },
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "choices": [
                        {
                            "frequency": {"scope": "name_per_turn"},
                            "restrictions": [
                                {
                                    "who": "self",
                                    "kind": "only",
                                    "action": "special_summon",
                                    "duration": "this_turn",
                                }
                            ],
                        },
                        {"actions": [{"verb": "draw", "amount": 1}]},
                    ],
                }
            ],
        }
    )
    repo = InMemoryIRRepository([card])
    repo.save_ir(ir, status="extracted", extractor_version="v", model="m")
    lines = "\n".join(card_lines(IRIndex.load(repo), 1))
    assert "重ねる相手: ランク 5〜6" in lines
    assert "召喚の手順: special_summon コスト: リリースする" in lines
    assert "選択肢1\n    - 回数制限: 名称ターン1\n    - 制約: 自分 / only" in lines
    assert "選択肢2\n    - 処理1: ドローする" in lines
