"""The synergy skill's tool reference lists the whole query vocabulary."""

from pathlib import Path

from ocg_card_db.ir.vocab import EventType, Verb, Zone

REFERENCE = Path(__file__).resolve().parents[3] / ".claude/skills/synergy/reference.md"


def test_reference_lists_every_vocabulary_value() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    missing = [
        m.value for enum in (Zone, Verb, EventType) for m in enum if f"`{m.value}`" not in text
    ]
    assert missing == []
