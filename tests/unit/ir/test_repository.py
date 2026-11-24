import pytest

from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.repository import (
    CallRecord,
    CardRecord,
    InMemoryIRRepository,
    ReviewedOverwriteError,
    project,
)

IR = {
    "cid": 7,
    "source_hash": "a" * 64,
    "archetypes": [{"name": "架空", "relation": "name_contains"}],
    "name_aliases": [{"name": "架空の女王", "zones": ["field", "gy"]}],
    "summon": {"materials": {"method": "link", "min": 2}},
    "effects": [
        {
            "label": "1",
            "kind": "trigger",
            "frequency": {"scope": "name_per_turn"},
            "events": [{"event": "link_summoned"}],
            "costs": [{"verb": "discard", "from_zones": ["hand"]}],
            "actions": [
                {"verb": "special_summon", "from_zones": ["gy"], "to_zone": "monster_zone"}
            ],
            "choices": [{"actions": [{"verb": "draw", "amount": 1}]}],
            "restrictions": [
                {"who": "self", "kind": "only", "action": "special_summon", "duration": "this_turn"}
            ],
        }
    ],
}


def make_ir(source_hash: str = "a" * 64) -> CardEffectIR:
    return CardEffectIR.model_validate({**IR, "source_hash": source_hash})


def test_projection_rows() -> None:
    p = project(make_ir())
    assert p.effects[0][:5] == (7, "1", "trigger", [], ["name_per_turn"])
    assert [row[3] for row in p.actions] == ["cost", "action", "choice"]
    assert [row[2] for row in p.actions] == [0, 1, 2]
    assert p.events[0][3] == "link_summoned"
    assert p.materials is not None and p.materials[1:4] == ("link", 2, None)
    assert p.archetypes == [(7, "架空", "name_contains")]
    assert p.aliases == [(7, "架空の女王", ["field", "gy"])]
    assert p.restrictions[0][3:6] == ("self", "only", "special_summon")


def test_save_and_load() -> None:
    repo = InMemoryIRRepository()
    repo.save_ir(make_ir(), status="extracted", extractor_version="v1", model="opus")
    stored = repo.stored([7])[7]
    assert stored.status == "extracted"
    assert stored.ir == make_ir()
    assert 7 in repo.projections


def test_reviewed_is_protected_while_text_is_unchanged() -> None:
    repo = InMemoryIRRepository()
    repo.save_ir(make_ir(), status="reviewed", extractor_version="v1", model=None)
    with pytest.raises(ReviewedOverwriteError):
        repo.save_ir(make_ir(), status="extracted", extractor_version="v2", model="opus")
    with pytest.raises(ReviewedOverwriteError):
        repo.save_failure(7, "a" * 64, extractor_version="v2", model="opus", error="x")
    repo.save_ir(
        make_ir(),
        status="reviewed",
        extractor_version="v1",
        model=None,
        allow_overwrite_reviewed=True,
    )


def test_changed_text_allows_overwrite() -> None:
    repo = InMemoryIRRepository()
    repo.save_ir(make_ir(), status="reviewed", extractor_version="v1", model=None)
    repo.save_ir(make_ir("b" * 64), status="needs_review", extractor_version="v2", model="opus")
    assert repo.stored()[7].status == "needs_review"


def test_failure_clears_projection() -> None:
    repo = InMemoryIRRepository()
    repo.save_ir(make_ir(), status="extracted", extractor_version="v1", model="opus")
    repo.save_failure(7, "a" * 64, extractor_version="v1", model="opus", error="boom")
    assert repo.stored()[7].ir is None
    assert 7 not in repo.projections


def test_calls_and_cards() -> None:
    card = CardRecord(7, "架空", "", None, "a" * 64, "monster")
    repo = InMemoryIRRepository([card])
    repo.add_call(CallRecord("r", "opus", (7,), "success", duration_ms=10))
    repo.add_call(CallRecord("r", "sonnet", (7,), "success"))
    assert [c.model for c in repo.recent_calls("opus")] == ["opus"]
    assert repo.load_cards([7]) == [card]
    assert repo.load_cards([8]) == []
