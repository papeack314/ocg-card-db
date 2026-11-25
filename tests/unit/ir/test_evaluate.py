import copy
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ocg_card_db.ir.evaluate import Comparison, compare, effect_component
from ocg_card_db.ir.model import ArchetypeLink, CardEffectIR, Effect

GOLD: dict[str, Any] = {
    "cid": 1,
    "source_hash": "a" * 64,
    "archetypes": [{"name": "架空", "relation": "treated_as"}],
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


def test_fresh_evaluate_keeps_stored_irs_and_hides_own_answer(tmp_path: Path) -> None:
    """Each fold is extracted with examples from the other fold only (T072)."""
    from ocg_card_db.ir.evaluate import GoldEntry, fresh_evaluate, write_gold
    from ocg_card_db.ir.extractor import BatchItem, ExtractResult
    from ocg_card_db.ir.model import CardBody
    from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository

    text = "①：自分は１枚ドローする。"
    cards = [
        CardRecord(i, f"架空{i}", text, None, "h" * 64, "monster", frozenset({"効果"}))
        for i in (1, 2, 3, 4)
    ]
    repo = InMemoryIRRepository(cards)
    gold = []
    for c in cards:
        ir = CardEffectIR.model_validate(
            {
                "cid": c.cid,
                "source_hash": "h" * 64,
                "effects": [{"label": "1", "kind": "ignition", "actions": [{"verb": "draw"}]}],
            }
        )
        gold.append(GoldEntry(write_gold(ir, tmp_path), ir))
        repo.save_ir(ir, status="reviewed", extractor_version="v", model=None)
    seen: list[tuple[list[int], list[str]]] = []

    class Fake:
        model = "fake"

        def __init__(self, examples: Sequence[str]) -> None:
            self.examples = list(examples)

        def extract(self, batch: Sequence[BatchItem]) -> ExtractResult:
            cids = [i.card.cid for i in batch]
            seen.append((cids, self.examples))
            bodies = {
                c: CardBody.model_validate(
                    {
                        "cid": c,
                        "effects": [
                            {"label": "1", "kind": "ignition", "actions": [{"verb": "draw"}]}
                        ],
                    }
                )
                for c in cids
            }
            return ExtractResult("success", bodies=bodies, cost_usd_equiv=0.1)

    result = fresh_evaluate(repo, gold, tmp_path, Fake, examples=3)
    assert result.comparison.metrics()["actions"] == 1.0
    assert result.calls == 2 and round(result.cost_usd_equiv, 2) == 0.2
    for cids, examples in seen:
        for cid in cids:
            assert not any(f"cid {cid}:" in e for e in examples)  # no card sees its own answer
    assert all(row.status == "reviewed" for row in repo.stored().values())
    assert len(repo.calls) == 2


def test_equivalent_wordings_compare_equal() -> None:
    """research R11 (2026-11-25): implied parts and redundant 「モンスター」 are not mismatches."""
    from ocg_card_db.ir.evaluate import canonical, canonical_materials

    monster = {"op": "card_type", "values": ["monster"]}
    light = {"op": "attribute", "values": ["光属性"]}
    assert canonical({"op": "and", "args": [light, monster]}) == canonical(light)
    assert canonical({"op": "unknown", "note": "a"}) == canonical({"op": "unknown", "note": "b"})
    plain = {"method": "link", "slots": [{"filter": monster, "count": {"min": 2, "max": None}}]}
    assert canonical_materials(plain) == canonical_materials(
        {"method": "link", "min": 2, "slots": []}
    )
    synchro = {
        "method": "synchro",
        "slots": [{"count": {"min": 1, "max": 1}}, {"count": {"min": 2, "max": None}}],
    }
    assert canonical_materials(synchro)["min"] == 3
    a = Effect.model_validate(
        {"label": "1", "kind": "quick", "costs": [{"verb": "discard", "from_zones": ["hand"]}]}
    )
    b = Effect.model_validate(
        {
            "label": "1",
            "kind": "quick",
            "costs": [{"verb": "discard", "object": {"zones": ["hand"]}, "to_zone": "gy"}],
        }
    )
    assert effect_component(a, "actions") == effect_component(b, "actions")


def test_name_contains_is_not_compared() -> None:
    """It is derived from the card name at query time (research R11, 2026-11-25)."""
    gold = ir(copy.deepcopy(GOLD))
    got = gold.model_copy(deep=True)
    got.archetypes.append(ArchetypeLink(name="架空の別名", relation="name_contains"))
    comp = Comparison()
    compare(gold, got, "架空", comp)
    assert comp.metrics()["archetypes"] == 1.0
