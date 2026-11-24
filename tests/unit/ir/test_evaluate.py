import copy
from collections.abc import Callable
from typing import Any

from ocg_card_db.ir.evaluate import Comparison, compare, effect_component
from ocg_card_db.ir.model import CardEffectIR, Effect

GOLD: dict[str, Any] = {
    "cid": 1,
    "source_hash": "a" * 64,
    "archetypes": [{"name": "架空", "relation": "name_contains"}],
    "summon": {"materials": {"method": "link", "min": 2, "span": {"start": 0, "end": 3}}},
    "effects": [
        {
            "label": "1",
            "kind": "trigger",
            "frequency": {"scope": "name_per_turn"},
            "events": [{"event": "link_summoned"}],
            "costs": [{"verb": "discard", "from_zones": ["hand"]}],
            "actions": [
                {
                    "verb": "special_summon",
                    "from_zones": ["gy", "deck"],
                    "object": {
                        "filter": {
                            "op": "and",
                            "args": [
                                {"op": "attribute", "values": ["風属性", "地属性"]},
                                {"op": "level", "max": 4},
                            ],
                        }
                    },
                }
            ],
            "restrictions": [
                {"who": "self", "kind": "only", "action": "special_summon", "duration": "this_turn"}
            ],
        },
        {"label": "2", "kind": "continuous"},
    ],
}


def ir(data: dict[str, Any]) -> CardEffectIR:
    return CardEffectIR.model_validate(data)


def run(got: dict[str, Any] | None) -> Comparison:
    comp = Comparison()
    compare(ir(GOLD), ir(got) if got else None, "架空", comp)
    return comp


def test_identical_is_all_hits() -> None:
    comp = run(GOLD)
    assert all(v == 1.0 for v in comp.metrics().values())
    assert comp.mismatches == []


def test_order_insensitive_and_span_insensitive() -> None:
    got = copy.deepcopy(GOLD)
    action = got["effects"][0]["actions"][0]
    action["from_zones"] = ["deck", "gy"]
    action["object"]["filter"]["args"].reverse()
    action["object"]["filter"]["args"][1]["values"] = ["地属性", "風属性"]
    got["summon"]["materials"]["span"] = {"start": 5, "end": 9}
    assert run(got).mismatches == []


def test_each_component_detects_changes() -> None:
    changes: dict[str, Callable[[dict[str, Any]], object]] = {
        "kind": lambda g: g["effects"][0].update(kind="ignition"),
        "frequency": lambda g: g["effects"][0].update(frequency=None),
        "events": lambda g: g["effects"][0].update(events=[{"event": "special_summoned"}]),
        "actions": lambda g: g["effects"][0]["costs"][0].update(verb="banish"),
        "filters": lambda g: g["effects"][0]["actions"][0]["object"]["filter"]["args"].pop(),
        "restrictions": lambda g: g["effects"][0]["restrictions"][0].update(duration="permanent"),
        "materials": lambda g: g["summon"]["materials"].update(min=3),
        "archetypes": lambda g: g["archetypes"].clear(),
        "effects": lambda g: g["effects"].pop(),
    }
    for component, change in changes.items():
        got = copy.deepcopy(GOLD)
        change(got)
        comp = run(got)
        assert {m["component"] for m in comp.mismatches} >= {component}, component
        assert comp.metrics()[component] < 1.0


def test_missing_extraction_counts_as_mismatch() -> None:
    comp = run(None)
    assert comp.metrics()["effects"] == 0.0
    assert comp.metrics()["kind"] == 0.0


def test_effect_component_of_missing_effect() -> None:
    assert effect_component(None, "kind") is None
    effect = Effect(label="1", kind="rule")
    assert effect_component(effect, "events") == []
