import pytest

from ocg_card_db.ir.vocab import (
    EVENT_PARENTS,
    EventType,
    Verb,
    Zone,
    ancestors,
    is_subevent,
    label,
    parent_pairs,
    zones_overlap,
)

E = EventType


@pytest.mark.parametrize(
    ("child", "ancestor"),
    [
        (E.SYNCHRO_SUMMONED, E.SPECIAL_SUMMONED),
        (E.SYNCHRO_SUMMONED, E.SUMMONED_OR_SPECIAL_SUMMONED),
        (E.LINK_SUMMONED, E.SPECIAL_SUMMONED),
        (E.SPECIAL_SUMMONED, E.SUMMONED_OR_SPECIAL_SUMMONED),
        (E.NORMAL_SUMMONED, E.SUMMONED_OR_SPECIAL_SUMMONED),
        (E.RETURNED_TO_HAND, E.ADDED_TO_HAND_EXCEPT_DRAW),
        (E.SEARCHED, E.ADDED_TO_HAND_EXCEPT_DRAW),
        (E.ADDED_TO_HAND_EXCEPT_DRAW, E.ADDED_TO_HAND),
        (E.SENT_TO_GY_AS_MATERIAL, E.SENT_TO_GY),
        (E.SENT_TO_GY_AS_COST, E.SENT_TO_GY),
        (E.DESTROYED_AND_SENT_TO_GY, E.SENT_TO_GY),
        (E.DESTROYED_AND_SENT_TO_GY, E.DESTROYED),
    ],
)
def test_required_subsumptions(child: EventType, ancestor: EventType) -> None:
    assert is_subevent(child, ancestor)
    assert not is_subevent(ancestor, child)


def test_event_is_subevent_of_itself() -> None:
    assert is_subevent(E.BANISHED, E.BANISHED)


def test_unrelated_events() -> None:
    assert not is_subevent(E.DRAWN, E.ADDED_TO_HAND_EXCEPT_DRAW)
    assert not is_subevent(E.BANISHED, E.SENT_TO_GY)
    assert ancestors(E.PHASE) == frozenset()


def test_parent_pairs_cover_all_parents() -> None:
    pairs = set(parent_pairs())
    assert (E.DESTROYED_AND_SENT_TO_GY, E.DESTROYED) in pairs
    assert len(pairs) == sum(len(p) for p in EVENT_PARENTS.values())


def test_every_identifier_has_a_label() -> None:
    for enum in (Zone, Verb, EventType):
        for member in enum:
            assert label(member)


def test_field_zone_overlap() -> None:
    assert zones_overlap(Zone.FIELD, Zone.MONSTER_ZONE)
    assert zones_overlap(Zone.SPELL_TRAP_ZONE, Zone.FIELD)
    assert not zones_overlap(Zone.MONSTER_ZONE, Zone.SPELL_TRAP_ZONE)
    assert not zones_overlap(Zone.GY, Zone.FIELD)


def test_same_identifier_in_different_vocabularies_keeps_its_own_label() -> None:
    assert label(Zone.BANISHED) == "除外"
    assert label(EventType.BANISHED) == "除外された"
