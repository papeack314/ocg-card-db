from typing import Any

import pytest

from ocg_card_db.ir.query import QueryError, RoleQuery, load_query
from tests.unit.ir.scenario import index


def names(query: dict[str, Any]) -> list[str]:
    return sorted({h.card_name for h in index().search(RoleQuery.model_validate(query))})


def test_parent_event_matches_child_event() -> None:
    query = {
        "card": {
            "filter": {
                "op": "and",
                "args": [
                    {"op": "monster_type", "values": ["synchro"]},
                    {"op": "level", "min": 5, "max": 5},
                ],
            },
            "summon": {"method": "synchro", "generic_materials": True},
        },
        "effect": {"event": {"event": "special_summoned", "subject": "self"}},
    }
    assert names(query) == ["架空神", "架空騎士"]


def test_tuner_reviving_itself_from_gy() -> None:
    query = {
        "card": {
            "filter": {
                "op": "and",
                "args": [
                    {"op": "attribute", "values": ["地属性", "風属性"]},
                    {"op": "monster_type", "values": ["tuner"]},
                ],
            }
        },
        "effect": {"action": {"verb": "special_summon", "from_zones": ["gy"]}},
    }
    assert names(query) == ["架空シンクロン"]


def test_extra_deck_searcher_of_earth_machine_inside_choice() -> None:
    query = {
        "card": {"filter": {"op": "monster_type", "values": ["fusion", "synchro", "xyz", "link"]}},
        "effect": {
            "action": {
                "verb": "add_to_hand",
                "from_zones": ["deck"],
                "object_filter": {
                    "op": "and",
                    "args": [
                        {"op": "attribute", "values": ["地属性"]},
                        {"op": "race", "values": ["機械族"]},
                    ],
                },
            }
        },
    }
    hits = index().search(RoleQuery.model_validate(query))
    by_name = {h.card_name: h.strength for h in hits}
    assert by_name["架空嵐"] == "always"
    # 架空騎士 searches "any card" from the deck: it may also hit, but only as possible.
    assert by_name.get("架空騎士") == "possible"
    assert hits[0].card_name == "架空嵐"


def test_link_with_tuner_in_materials() -> None:
    query = {
        "card": {
            "filter": {"op": "attribute", "values": ["風属性"]},
            "summon": {
                "method": "link",
                "group_contains": {"op": "monster_type", "values": ["tuner"]},
            },
        }
    }
    hits = index().search(RoleQuery.model_validate(query))
    assert [h.card_name for h in hits] == ["架空竜王"]
    assert hits[0].effect_label is None


def test_restriction_and_duration() -> None:
    query = {
        "effect": {
            "restriction": {
                "who": "self",
                "kind": "only",
                "action": "special_summon",
                "duration": "this_turn",
            }
        }
    }
    hits = index().search(RoleQuery.model_validate(query))
    assert [(h.card_name, h.effect_label) for h in hits] == [("架空の分身", "3")]
    assert any(r.rule == "restriction" for r in hits[0].reasons)


def test_results_are_deterministic() -> None:
    query = RoleQuery.model_validate({"effect": {"kind": ["trigger"]}})
    first = [(h.cid, h.effect_label) for h in index().search(query)]
    assert first == [(h.cid, h.effect_label) for h in index().search(query)]
    assert len(index().search(query, limit=2)) == 2


def test_load_query() -> None:
    assert load_query('{"effect": {"kind": ["quick"]}}').effect is not None
    with pytest.raises(QueryError):
        load_query('{"effect": {"bogus": 1}}')
