import json
from typing import Any

import pytest
from pydantic import ValidationError

from ocg_card_db.ir.model import (
    IR_VERSION,
    CardBody,
    CardEffectIR,
    Count,
    ExtractionOutput,
    FAnd,
    Span,
    json_schema,
)

LINK_WITH_CONDITIONAL_LOCK: dict[str, Any] = {
    "cid": 1,
    "source_hash": "h",
    "summon": {
        "normal_summonable": False,
        "materials": {
            "method": "link",
            "min": 2,
            "group": [
                {
                    "kind": "contains",
                    "count": 1,
                    "filter": {"op": "monster_type", "values": ["tuner"]},
                }
            ],
        },
    },
    "effects": [
        {
            "label": "2",
            "kind": "continuous",
            "zones": ["monster_zone"],
            "conditions": [
                {
                    "kind": "self_equipped_with",
                    "subject": {"ref": "cards", "filter": {"op": "archetype", "name": "架空竜"}},
                }
            ],
            "restrictions": [
                {
                    "who": "opponent",
                    "kind": "cannot",
                    "action": "activate",
                    "filter": {"op": "card_type", "values": ["monster"]},
                    "from_zones": ["gy"],
                    "duration": "while_condition",
                }
            ],
        },
        {
            "label": "3",
            "kind": "quick",
            "frequency": {"scope": "name_per_turn"},
            "events": [
                {
                    "event": "effect_activated",
                    "subject": {
                        "ref": "triggering_effect",
                        "controller": "opponent",
                        "filter": {"op": "card_type", "values": ["spell", "trap"]},
                    },
                }
            ],
            "costs": [
                {
                    "verb": "send_to_gy",
                    "from_zones": ["field"],
                    "object": {"filter": {"op": "state", "value": "equip_card"}},
                }
            ],
            "actions": [
                {"verb": "negate_effect", "object": {"ref": "triggering_effect"}},
                {
                    "verb": "destroy",
                    "sequence": "then",
                    "optional": True,
                    "object": {"ref": "triggering_card"},
                },
            ],
            "choices": [
                {
                    "actions": [
                        {
                            "verb": "special_summon",
                            "from_zones": ["hand", "deck", "gy"],
                            "object": {
                                "filter": {
                                    "op": "and",
                                    "args": [
                                        {"op": "attribute", "values": ["地属性", "風属性"]},
                                        {"op": "not", "arg": {"op": "level", "min": 5}},
                                    ],
                                }
                            },
                        }
                    ]
                }
            ],
            "span": {"start": 10, "end": 40},
        },
    ],
}


def test_round_trip() -> None:
    ir = CardEffectIR.model_validate(LINK_WITH_CONDITIONAL_LOCK)
    again = CardEffectIR.model_validate(ir.model_dump(mode="json"))
    assert again == ir
    nested = ir.effects[1].choices[0].actions[0].object.filter
    assert isinstance(nested, FAnd)
    assert ir.ir_version == IR_VERSION == 3


def test_unknown_verb_is_rejected() -> None:
    data = json.loads(json.dumps(LINK_WITH_CONDITIONAL_LOCK))
    data["effects"][1]["actions"][0]["verb"] = "teleport"
    with pytest.raises(ValidationError):
        CardEffectIR.model_validate(data)


def test_unknown_attribute_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractionOutput.model_validate(
            {
                "cards": [
                    {
                        "cid": 2,
                        "effects": [
                            {
                                "label": "1",
                                "kind": "ignition",
                                "actions": [
                                    {
                                        "verb": "draw",
                                        "object": {"filter": {"op": "attribute", "values": ["土"]}},
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
        )


def test_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Span.model_validate({"start": 0, "end": 1, "text": "x"})


@pytest.mark.parametrize(("start", "end"), [(5, 5), (6, 5)])
def test_span_requires_start_before_end(start: int, end: int) -> None:
    with pytest.raises(ValidationError):
        Span(start=start, end=end)


def test_count_range() -> None:
    assert Count(min=0, max=None).max is None
    with pytest.raises(ValidationError):
        Count(min=3, max=2)


def test_json_schema_is_plain_any_of_with_defs() -> None:
    schema = json_schema()
    text = json.dumps(schema)
    assert "$defs" in schema
    assert "oneOf" not in text
    assert "discriminator" not in text
    assert schema["$defs"]["Span"]["additionalProperties"] is False
    assert schema["properties"]["cards"]["type"] == "array"


def test_dump_keeps_meaningful_none() -> None:
    from ocg_card_db.ir.model import Count, Effect

    assert Count(min=2, max=None).dump() == {"min": 2, "max": None}
    assert Count.model_validate(Count(min=2, max=None).dump()).max is None
    dumped = Effect(label="1", kind="ignition").dump()
    assert "span" not in dumped and "frequency" not in dumped


def test_new_vocabulary_validates() -> None:
    from ocg_card_db.ir.model import CardBody

    body = CardBody.model_validate(
        {
            "cid": 1,
            "activation_permits": [{"where": "hand"}],
            "summon": {
                "alt_procedures": [
                    {"method": "xyz_overlay", "overlay_on": {"op": "rank", "min": 5}}
                ]
            },
            "effects": [
                {
                    "label": "1",
                    "kind": "quick",
                    "restrictions": [
                        {
                            "who": "opponent",
                            "kind": "cannot",
                            "action": "activate",
                            "in_response_to": {"ref": "self"},
                            "duration": "this_chain",
                        },
                        {
                            "who": "self",
                            "kind": "limit",
                            "count": 1,
                            "action": "activate",
                            "duration": "this_turn",
                        },
                    ],
                    "protections": [
                        {"against": "effects", "by": "opponent", "activated_only": True}
                    ],
                    "replacements": [
                        {
                            "subject": {"ref": "cards"},
                            "instead_of": "sent_to_gy",
                            "to_zone": "banished",
                        }
                    ],
                    "lingering": [
                        {"events": [{"event": "special_summoned"}], "actions": [{"verb": "draw"}]}
                    ],
                }
            ],
        }
    )
    assert body.effects[0].protections[0].activated_only
    assert CardBody.model_validate(body.dump()) == body


def test_cannot_be_negated_is_a_protection_not_a_restriction() -> None:
    from ocg_card_db.ir.model import Protection

    p = Protection.model_validate({"against": "negate_effect"})
    assert p.subject.ref == "self"
    try:
        Protection.model_validate({"against": "negate"})
    except ValueError:
        pass
    else:
        raise AssertionError("bare 'negate' must not be accepted")


def test_v2_document_is_read_as_v3() -> None:
    """Fields moved to tags become annotations; notes become unsupported (vocabulary.md)."""
    v2 = {
        "cid": 9,
        "summon": {"alt_procedures": [{"to_spot": "center_main_monster_zone"}]},
        "effects": [
            {
                "label": "1",
                "kind": "quick",
                "activator": "event_player",
                "choice_mode": "all_applicable",
                "timing": {"phase_moment": "start"},
                "frequencies": [{"scope": "per_attack"}, {"scope": "name_per_turn"}],
                "events": [{"event": "after_damage_calculation", "subject": {"ref": "battling"}}],
                "actions": [
                    {"verb": "look"},
                    {"verb": "draw", "note": "something", "random": True, "count": {"values": [3]}},
                    {"verb": "change_atk_def", "operation": "swap", "original": True},
                    {"verb": "token_summon", "token": {"level": 1, "atk": 0, "defense": 0}},
                    {"verb": "negate_effect", "object": {"spot": "this_column"}},
                ],
                "restrictions": [
                    {"who": "self", "kind": "cannot", "action": "declare", "duration": "this_turn"},
                    {
                        "who": "opponent",
                        "kind": "cannot",
                        "action": "attack",
                        "duration": "turns",
                        "turns": 2,
                    },
                ],
            }
        ],
    }
    body = CardBody.model_validate(v2)
    effect = body.effects[0]
    assert sorted({a.pattern for a in effect.annotations}) == [
        "activator",
        "battle_scope",
        "battle_timing_point",
        "choice_mode",
        "count_detail",
        "duration_counted_in_turns",
        "frequency_per_attack",
        "look",
        "original_value",
        "phase_moment",
        "random",
        "repeat_lock",
        "stat_swap",
        "token_stats",
        "zone_spot",
    ]
    assert str(effect.events[0].event) == "battle_timing"
    assert [f.scope for f in effect.frequencies] == ["name_per_turn"]
    assert [str(a.verb) for a in effect.actions][:2] == ["draw", "change_atk_def"]
    assert [r.action for r in effect.restrictions] == ["attack"]
    assert [u.note for u in body.unsupported] == ["something", "zone_spot (outside an effect)"]
    assert CardBody.model_validate(body.dump()) == body


def test_previous_action_condition() -> None:
    body = CardBody.model_validate(
        {
            "cid": 11,
            "effects": [
                {
                    "label": "1",
                    "kind": "quick",
                    "actions": [
                        {"verb": "destroy"},
                        {"verb": "change_atk_def", "condition": {"kind": "previous_action_done"}},
                    ],
                }
            ],
        }
    )
    condition = body.effects[0].actions[1].condition
    assert condition is not None and condition.kind == "previous_action_done"


def test_condition_with_an_event_reads_as_v3() -> None:
    """Condition.event is an EventSpec (a dict): the v2 reader must leave it alone."""
    body = CardBody.model_validate(
        {
            "cid": 13,
            "summon": {
                "alt_procedures": [
                    {
                        "method": "xyz_overlay",
                        "conditions": [
                            {
                                "kind": "event_this_turn",
                                "event": {"event": "battle_timing", "subject": {"ref": "cards"}},
                            }
                        ],
                    }
                ]
            },
        }
    )
    condition = body.summon.alt_procedures[0].conditions[0]
    assert condition.event is not None and str(condition.event.event) == "battle_timing"
