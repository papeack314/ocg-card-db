import pytest

from ocg_card_db.ir.query import PartRef, QueryError
from tests.unit.ir.scenario import cid_of, index


def keys(hits: list) -> set[tuple[str, str, str]]:  # type: ignore[type-arg]
    return {(h.card_name, h.effect_label, h.part) for h in hits}


def test_discarded_archetype_monster_can_be_revived() -> None:
    hits = index().consumers_of(PartRef(cid_of("架空月の使い"), "1", "cost:1"))
    by_key = {(h.card_name, h.part): h for h in hits}
    revive = by_key[("架空蘇生", "action:1")]
    assert revive.strength == "always"
    assert revive.reasons[0].rule == "zone"


def test_banish_cost_feeds_banished_trigger() -> None:
    hits = index().producers_for(PartRef(cid_of("架空神"), "2", "event"))
    by_key = {(h.card_name, h.part): h for h in hits}
    assert by_key[("架空学都", "cost:1")].strength == "always"


def test_equip_loop() -> None:
    idx = index()
    after_cost = idx.consumers_of(PartRef(cid_of("架空竜王"), "3", "cost:1"))
    assert ("架空竜騎士", "2", "event") in keys(after_cost)
    after_equip = idx.consumers_of(PartRef(cid_of("架空竜騎士"), "2", "action:1"))
    hit = next(h for h in after_equip if h.card_name == "架空竜王")
    assert (hit.effect_label, hit.part) == ("2", "condition")
    assert hit.reasons[0].rule == "equip_condition"


def test_triggers_on_the_same_synchro_summon() -> None:
    hits = index().simultaneous_with(PartRef(cid_of("架空精"), "3", "event"))
    found = {h.card_name: h.strength for h in hits}
    assert found["架空騎士"] == "always"
    assert found["架空神"] == "always"
    assert "架空の分身" not in found  # not a synchro monster


def test_bad_references() -> None:
    idx = index()
    with pytest.raises(QueryError):
        idx.consumers_of(PartRef(cid_of("架空月の使い"), "9", "cost:1"))
    with pytest.raises(QueryError):
        idx.consumers_of(PartRef(cid_of("架空月の使い"), "1", "cost:5"))
    with pytest.raises(QueryError):
        idx.consumers_of(PartRef(cid_of("架空月の使い"), "1", "oops"))
