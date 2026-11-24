from pathlib import Path

from ocg_card_db.ir.evaluate import build_examples, write_gold
from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository

TEXT = "①：発動できる。カードを１枚ドローする。"


def test_examples_take_text_from_the_database(tmp_path: Path) -> None:
    card = CardRecord(1, "架空1", TEXT, None, "a" * 64, "monster", frozenset({"効果"}))
    stale = CardRecord(2, "架空2", TEXT, None, "x" * 64, "monster", frozenset({"効果"}))
    gold = CardEffectIR.model_validate(
        {
            "cid": 1,
            "source_hash": "a" * 64,
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "span": {"start": 0, "end": len(TEXT)},
                    "actions": [{"verb": "draw", "amount": 1, "span": {"start": 8, "end": 19}}],
                }
            ],
        }
    )
    write_gold(gold, tmp_path)
    write_gold(gold.model_copy(update={"cid": 2}), tmp_path)
    for path in tmp_path.glob("*.json"):
        assert "ドロー" not in path.read_text(encoding="utf-8")

    examples = build_examples(InMemoryIRRepository([card, stale]), tmp_path)
    assert len(examples) == 1  # the stale one is skipped
    (example,) = examples
    assert "cid 1" in example and TEXT in example
    assert '"quote": "カードを１枚ドローする"' in example
    assert "source_hash" not in example
    assert build_examples(InMemoryIRRepository([card]), tmp_path, limit=0) == []
    assert build_examples(InMemoryIRRepository([card]), tmp_path / "missing") == []
