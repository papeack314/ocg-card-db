import json
from pathlib import Path

import pytest

from ocg_card_db.ir.evaluate import GoldError, evaluate, load_gold, load_gold_file, write_gold
from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository


def ir(source_hash: str = "a" * 64, cid: int = 1) -> CardEffectIR:
    return CardEffectIR.model_validate(
        {
            "cid": cid,
            "source_hash": source_hash,
            "effects": [
                {"label": "1", "kind": "ignition", "span": {"quote": "発動", "start": 0, "end": 2}}
            ],
        }
    )


def test_write_gold_drops_quotes(tmp_path: Path) -> None:
    path = write_gold(ir(), tmp_path)
    assert "発動" not in path.read_text(encoding="utf-8")
    assert load_gold_file(path).effects[0].span is not None


def test_reject_text_in_gold(tmp_path: Path) -> None:
    path = tmp_path / "1.json"
    path.write_text(ir().model_dump_json(), encoding="utf-8")
    with pytest.raises(GoldError, match=r"span\.quote"):
        load_gold_file(path)
    path.write_text(json.dumps({"cid": 1, "source_hash": "a" * 64, "text": "x"}), encoding="utf-8")
    with pytest.raises(GoldError):
        load_gold_file(path)


def test_stale_and_missing_gold_are_reported(tmp_path: Path) -> None:
    write_gold(ir("b" * 64, cid=1), tmp_path)
    write_gold(ir(cid=2), tmp_path)
    write_gold(ir(cid=3), tmp_path)
    cards = [
        CardRecord(1, "甲", "", None, "a" * 64, "monster"),
        CardRecord(3, "丙", "", None, "a" * 64, "monster"),
    ]
    repo = InMemoryIRRepository(cards)
    comp, warnings = evaluate(load_gold(tmp_path), repo)
    assert any("1.json" in w and "古い" in w for w in warnings)
    assert any("2.json" in w and "ない" in w for w in warnings)
    assert comp.totals["effects"] == 1  # only cid 3 is compared (and it was not extracted)
    assert comp.metrics()["effects"] == 0.0
