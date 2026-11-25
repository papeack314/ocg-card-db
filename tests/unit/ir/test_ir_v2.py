"""IR v2: several frequency limits, granted effects, modifiers, quantities (fictional cards)."""

from typing import Any

from ocg_card_db.ir.evaluate import Comparison, compare, effect_component
from ocg_card_db.ir.model import CardEffectIR, iter_effects, json_schema
from ocg_card_db.ir.query import IRIndex, PartRef, RoleQuery
from ocg_card_db.ir.repository import InMemoryIRRepository, project
from tests.unit.ir.scenario import monster

LINKED = {"op": "state", "value": "linked"}

# Shapes of 《ファイアウォール・ドラゴン》①, 《幻獄神メディクリウス》①, 《四花繚乱の霊使い》①,
# 《アマゾネス女帝》, 《冥王結界波》 and 《世海龍ジーランティス》 on fictional cards.
IRS: dict[int, dict[str, Any]] = {
    101: {
        "summon": {"normal_summonable": False, "materials": {"method": "link", "min": 2}},
        "effects": [
            {
                "label": "1",
                "kind": "quick",
                "frequencies": [{"scope": "name_per_turn"}, {"scope": "while_face_up_once"}],
                "timing": {"turn": "either"},
                "actions": [
                    {
                        "verb": "return_to_hand",
                        "from_zones": ["field", "gy"],
                        "controller": "either",
                        "targets": True,
                        "count": {"min": 1, "max": None},
                        "per": {"of": "co_linked_monsters"},
                    }
                ],
            }
        ],
    },
    102: {
        "summon": {"normal_summonable": False, "materials": {"method": "link", "min": 2}},
        "effects": [
            {
                "label": "1",
                "kind": "continuous",
                "grants": [
                    {
                        "condition": {
                            "kind": "quantity",
                            "quantity": {"of": "linked_monsters"},
                            "count": {"min": 1, "max": None},
                        },
                        "effects": [
                            {
                                "label": "1.1",
                                "kind": "ignition",
                                "frequencies": [{"scope": "card_per_turn"}],
                                "actions": [
                                    {"verb": "negate_effect", "controller": "opponent"},
                                    {
                                        "verb": "change_atk_def",
                                        "controller": "opponent",
                                        "operation": "halve",
                                    },
                                ],
                            }
                        ],
                    },
                    {
                        "condition": {
                            "kind": "quantity",
                            "quantity": {"of": "linked_monsters"},
                            "count": {"min": 3, "max": 3},
                        },
                        "effects": [
                            {
                                "label": "1.3",
                                "kind": "quick",
                                "timing": {"turn": "opponent"},
                                "actions": [
                                    {
                                        "verb": "banish",
                                        "from_zones": ["field"],
                                        "controller": "either",
                                    }
                                ],
                            }
                        ],
                    },
                ],
            }
        ],
    },
    103: {
        "summon": {"normal_summonable": False, "materials": {"method": "link", "min": 2}},
        "effects": [
            {
                "label": "1",
                "kind": "continuous",
                "actions": [
                    {
                        "verb": "change_atk_def",
                        "object": {"ref": "self"},
                        "amount": 300,
                        "operation": "increase",
                        "per": {
                            "of": "distinct_attributes",
                            "subject": {"ref": "cards", "zones": ["monster_zone"]},
                        },
                    }
                ],
                "modifiers": [{"kind": "piercing", "subject": {"ref": "cards", "filter": LINKED}}],
            }
        ],
    },
    104: {
        "effects": [
            {
                "label": "0",
                "kind": "ignition",
                "modifiers": [
                    {
                        "kind": "damage_zero",
                        "damage_to": "opponent",
                        "damage_type": "any",
                        "duration": "this_turn",
                    }
                ],
            }
        ]
    },
    105: {
        "summon": {"normal_summonable": False, "materials": {"method": "link", "min": 2}},
        "effects": [
            {
                "label": "0",
                "kind": "rule",
                "modifiers": [{"kind": "unique_on_field", "count": 1}],
                "restrictions": [
                    {
                        "who": "both",
                        "kind": "cannot",
                        "action": "use_as_material",
                        "subject": {"ref": "self"},
                        "material_for": ["fusion", "xyz"],
                        "duration": "permanent",
                    }
                ],
            }
        ],
    },
}

CARDS = [
    monster(101, "架空防壁竜", {"効果", "リンク"}, "光属性", "サイバース族", link=4),
    monster(102, "架空獄神", {"効果", "リンク"}, "光属性", "天使族", link=4),
    monster(103, "架空霊使い", {"効果", "リンク"}, "光属性", "魔法使い族", link=3),
    monster(104, "架空結界", {"効果"}, "闇属性", "悪魔族", level=4),
    monster(105, "架空海龍", {"効果", "リンク"}, "水属性", "海竜族", link=4),
]


def ir(cid: int) -> CardEffectIR:
    return CardEffectIR.model_validate({"cid": cid, "source_hash": "h" * 64, **IRS[cid]})


def index() -> IRIndex:
    repo = InMemoryIRRepository(CARDS)
    for cid in IRS:
        repo.save_ir(ir(cid), status="extracted", extractor_version="v", model="m")
    return IRIndex.load(repo)


def hits(effect: dict[str, Any]) -> list[tuple[str, str | None]]:
    found = index().search(RoleQuery.model_validate({"effect": effect}))
    return sorted((h.card_name, h.effect_label) for h in found)


def test_round_trip_keeps_new_parts() -> None:
    for cid in IRS:
        doc = ir(cid)
        assert CardEffectIR.model_validate(doc.dump()) == doc


def test_both_frequency_limits_are_kept_and_searchable() -> None:
    effect = ir(101).effects[0]
    assert [f.scope for f in effect.frequencies] == ["name_per_turn", "while_face_up_once"]
    assert hits({"frequency": "while_face_up_once"}) == [("架空防壁竜", "1")]
    assert hits({"frequency": "name_per_turn"}) == [("架空防壁竜", "1")]


def test_granted_effects_are_searched_and_projected() -> None:
    assert [e.label for e in iter_effects(ir(102).effects)] == ["1", "1.1", "1.3"]
    assert hits({"action": {"verb": "banish"}}) == [("架空獄神", "1.3")]
    labels = [row[1] for row in project(ir(102)).effects]
    assert labels == ["1", "1.1", "1.3"]


def test_modifiers_are_searchable() -> None:
    assert hits({"modifier": {"kind": "piercing"}}) == [("架空霊使い", "1")]
    assert hits({"modifier": {"kind": "damage_zero", "damage_to": "opponent"}}) == [
        ("架空結界", "0")
    ]
    assert hits({"modifier": {"kind": "unique_on_field"}}) == [("架空海龍", "0")]


def test_frequency_component_compares_every_limit() -> None:
    gold = ir(101)
    got = gold.model_copy(deep=True)
    got.effects[0].frequencies = got.effects[0].frequencies[:1]
    assert effect_component(gold.effects[0], "frequency") != effect_component(
        got.effects[0], "frequency"
    )
    comp = Comparison()
    compare(gold, got, "架空防壁竜", comp)
    assert comp.metrics()["frequency"] == 0.0


def test_granted_effects_are_compared() -> None:
    gold = ir(102)
    got = gold.model_copy(deep=True)
    got.effects[0].grants.pop()
    comp = Comparison()
    compare(gold, got, "架空獄神", comp)
    assert comp.metrics()["effects"] == 0.0


def test_schema_has_new_parts() -> None:
    defs = json_schema()["$defs"]
    assert {"Grant", "Modifier", "Quantity"} <= set(defs)
    assert "frequencies" in defs["Effect"]["properties"]
    assert "frequency" not in defs["Effect"]["properties"]


HAND_TRAP = {
    "effects": [
        {
            "label": "1",
            "kind": "quick",
            "zones": ["hand"],
            "events": [
                {
                    "event": "effect_activated",
                    "subject": {
                        "ref": "triggering_effect",
                        "includes_any": [
                            {"verb": "add_to_hand", "from_zones": ["deck"]},
                            {"verb": "special_summon", "from_zones": ["deck"]},
                        ],
                    },
                }
            ],
            "actions": [{"verb": "negate_effect", "object": {"ref": "triggering_effect"}}],
        }
    ]
}
RESOLVING = {
    "effects": [
        {
            "label": "1",
            "kind": "continuous",
            "events": [
                {
                    "event": "effect_resolving",
                    "subject": {
                        "ref": "triggering_effect",
                        "controller": "opponent",
                        "includes_any": [{"verb": "add_to_hand", "from_zones": ["deck"]}],
                    },
                }
            ],
            "actions": [
                {
                    "verb": "change_effect",
                    "object": {"ref": "triggering_effect"},
                    "optional": True,
                    "replaced_with": [{"verb": "draw", "amount": 1}],
                }
            ],
        }
    ]
}
SEARCHER = {
    "effects": [
        {
            "label": "1",
            "kind": "ignition",
            "actions": [{"verb": "add_to_hand", "from_zones": ["deck"]}],
        },
        {
            "label": "2",
            "kind": "ignition",
            "actions": [{"verb": "add_to_hand", "from_zones": ["gy"]}],
        },
    ]
}


def responder_index() -> IRIndex:
    cards = [
        monster(201, "架空うらら", {"効果", "チューナー"}, "炎属性", "アンデット族", level=3),
        monster(202, "架空の天", {"効果", "エクシーズ"}, "光属性", "天使族", rank=7),
        monster(203, "架空サーチャー", {"効果"}, "地属性", "戦士族", level=4),
    ]
    repo = InMemoryIRRepository(cards)
    for cid, data in ((201, HAND_TRAP), (202, RESOLVING), (203, SEARCHER)):
        doc = CardEffectIR.model_validate({"cid": cid, "source_hash": "h" * 64, **data})
        repo.save_ir(doc, status="extracted", extractor_version="v", model="m")
    return IRIndex.load(repo)


def test_responders_match_what_the_effect_contains() -> None:
    idx = responder_index()
    deck_search = idx.responders_to(PartRef(203, "1", "effect"))
    assert sorted(h.card_name for h in deck_search) == ["架空うらら", "架空の天"]
    assert idx.responders_to(PartRef(203, "2", "effect")) == []


def test_round_trip_of_battle_timing_conditions_and_positions() -> None:
    """Shapes of 《聖王の粉砕》《マルチャミー・プルリア》《無限泡影》《コズミック・ブレイザー》."""
    data: dict[str, Any] = {
        "cid": 301,
        "source_hash": "h" * 64,
        "effects": [
            {
                "label": "1",
                "kind": "quick",
                "mandatory": False,
                "timing": {"phases": ["main"], "phase_moment": "start"},
                "choices": [
                    {
                        "events": [{"event": "summoning", "subject": {"ref": "cards"}}],
                        "actions": [
                            {"verb": "negate_effect", "object": {"ref": "triggering_card"}}
                        ],
                    },
                    {
                        "events": [{"event": "damage_calculation"}],
                        "restrictions": [
                            {
                                "who": "opponent",
                                "kind": "cannot",
                                "action": "direct_attack",
                                "duration": "turns",
                                "turns": 2,
                                "turns_of": "opponent",
                            }
                        ],
                    },
                ],
                "actions": [
                    {"verb": "negate_effect", "targets": True},
                    {
                        "verb": "destroy",
                        "sequence": "also",
                        "condition": {
                            "kind": "cards_exist",
                            "subject": {"filter": {"op": "card_type", "values": ["trap"]}},
                        },
                    },
                    {
                        "verb": "negate_effect",
                        "object": {"ref": "cards", "spot": "this_column"},
                        "condition": {
                            "kind": "self_state",
                            "subject": {
                                "ref": "self",
                                "filter": {"op": "state", "value": "activated_from_set"},
                            },
                        },
                    },
                    {
                        "verb": "return_to_deck",
                        "deck_position": "bottom",
                        "count": {"min": 1, "max": None, "per": {"of": "excess"}},
                    },
                ],
                "conditions": [
                    {
                        "kind": "quantity",
                        "quantity": {"of": "cards", "subject": {"zones": ["hand"]}},
                        "than": {"of": "cards", "subject": {"controller": "opponent"}},
                        "offset": 6,
                        "compare": "more",
                    }
                ],
                "frequencies": [{"scope": "per_attack"}],
            }
        ],
    }
    doc = CardEffectIR.model_validate(data)
    assert CardEffectIR.model_validate(doc.dump()) == doc
    labels = [row[2] for row in project(doc).events]
    assert labels == [0, 1]  # both option triggers become event rows


def test_option_trigger_is_searchable() -> None:
    repo = InMemoryIRRepository(
        [monster(302, "架空の宣告竜", {"効果", "シンクロ"}, "光属性", "ドラゴン族", level=8)]
    )
    doc = CardEffectIR.model_validate(
        {
            "cid": 302,
            "source_hash": "h" * 64,
            "effects": [
                {
                    "label": "1",
                    "kind": "quick",
                    "choices": [{"events": [{"event": "summoning", "subject": {"ref": "cards"}}]}],
                }
            ],
        }
    )
    repo.save_ir(doc, status="extracted", extractor_version="v", model="m")
    query = RoleQuery.model_validate({"effect": {"event": {"event": "summoning"}}})
    assert [h.card_name for h in IRIndex.load(repo).search(query)] == ["架空の宣告竜"]


def test_choice_costs_are_costs_and_control_until_round_trips() -> None:
    doc = CardEffectIR.model_validate(
        {
            "cid": 303,
            "source_hash": "h" * 64,
            "summon": {
                "alt_procedures": [
                    {
                        "method": "tribute_summon",
                        "to_field": "tributes_controller",
                        "control_until": "next_turn_end_phase",
                    }
                ]
            },
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "choices": [
                        {
                            "costs": [{"verb": "send_to_gy", "from_zones": ["extra_deck"]}],
                            "actions": [{"verb": "destroy", "targets": True}],
                        },
                        {
                            "actions": [
                                {
                                    "verb": "special_summon",
                                    "from_zones": ["gy"],
                                    "controller": "either",
                                    "to_controller": "self",
                                },
                                {"verb": "take_control", "until": "end_phase"},
                            ]
                        },
                    ],
                }
            ],
        }
    )
    assert CardEffectIR.model_validate(doc.dump()) == doc
    roles = [(row[3], row[4]) for row in project(doc).actions]
    assert ("cost", "send_to_gy") in roles
    repo = InMemoryIRRepository([monster(303, "架空の選択", {"効果"}, "光属性", "天使族", level=4)])
    repo.save_ir(doc, status="extracted", extractor_version="v", model="m")
    query = RoleQuery.model_validate(
        {"effect": {"action": {"role": "cost", "verb": "send_to_gy", "from_zones": ["extra_deck"]}}}
    )
    assert [h.card_name for h in IRIndex.load(repo).search(query)] == ["架空の選択"]


def test_round_trip_of_delayed_random_and_material_actions() -> None:
    """Shapes of 《PSYフレームギア》, 《マルチャミー・プルリア》 and 《I：Pマスカレーナ》."""
    actions: list[dict[str, Any]] = [
        {"verb": "special_summon", "ignore_summon_conditions": True},
        {"verb": "banish", "object": {"ref": "previous_object"}, "at": "end_phase"},
        {"verb": "return_to_deck", "random": True, "deck_position": "bottom"},
        {"verb": "banish", "position": "face_down"},
        {"verb": "change_atk_def", "stat": "atk", "until": "turn_end"},
        {
            "verb": "link_summon",
            "material_from": ["monster_zone"],
            "material_includes": {"op": "state", "value": "this_card"},
        },
    ]
    doc = CardEffectIR.model_validate(
        {
            "cid": 304,
            "source_hash": "h" * 64,
            "effects": [{"label": "1", "kind": "quick", "actions": actions}],
        }
    )
    assert CardEffectIR.model_validate(doc.dump()) == doc


def test_round_trip_of_common_verbs_and_details() -> None:
    """Shapes of 《コズミック・サイクロン》《次元障壁》《赤き竜》《強欲で金満な壺》 and others."""
    actions: list[dict[str, Any]] = [
        {"verb": "pay_lp", "amount": 1000},
        {"verb": "declare", "declares": "type"},
        {"verb": "special_summon", "treated_as_summon": "synchro", "from_zones": ["extra_deck"]},
        {
            "verb": "token_summon",
            "token": {
                "name": "架空トークン",
                "race": "アンデット族",
                "level": 1,
                "atk": 0,
                "defense": 0,
            },
        },
        {"verb": "banish", "from_zones": ["extra_deck"], "count": {"values": [3, 6]}},
        {"verb": "draw", "amount": 1, "per": {"of": "previous_count", "divide_by": 3}},
        {"verb": "negate_summon"},
        {"verb": "skip_phase", "phase": "draw"},
        {"verb": "place_counter", "counter": "架空カウンター", "amount": 1},
        {"verb": "change_atk_def", "stat": "atk", "original": True, "amount": 3000},
        {"verb": "fusion_summon", "material_to": "banished", "material_from": ["gy"]},
        {
            "verb": "equip",
            "object": {"ref": "self"},
            "equip_to": {"ref": "cards", "zones": ["monster_zone"]},
        },
        {"verb": "send_to_gy", "from_zones": ["deck"], "from_top": 3, "chooser": "opponent"},
    ]
    doc = CardEffectIR.model_validate(
        {
            "cid": 305,
            "source_hash": "h" * 64,
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "on_card_activation": True,
                    "choice_mode": "all_applicable",
                    "actions": actions,
                    "restrictions": [
                        {
                            "who": "opponent",
                            "kind": "cannot",
                            "action": "activate",
                            "on_event": {"event": "fusion_summoned", "subject": {"ref": "cards"}},
                            "duration": "this_turn",
                        }
                    ],
                }
            ],
        }
    )
    assert CardEffectIR.model_validate(doc.dump()) == doc
    assert "values" not in doc.effects[0].actions[0].count.dump()


def test_alternative_actions_are_searchable() -> None:
    repo = InMemoryIRRepository([monster(306, "架空の選別", {"効果"}, "闇属性", "悪魔族", level=4)])
    doc = CardEffectIR.model_validate(
        {
            "cid": 306,
            "source_hash": "h" * 64,
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "actions": [
                        {
                            "verb": "add_to_hand",
                            "from_zones": ["deck"],
                            "alternatives": [{"verb": "special_summon", "from_zones": ["deck"]}],
                        }
                    ],
                }
            ],
        }
    )
    repo.save_ir(doc, status="extracted", extractor_version="v", model="m")
    query = RoleQuery.model_validate(
        {"effect": {"action": {"verb": "special_summon", "from_zones": ["deck"]}}}
    )
    assert [h.card_name for h in IRIndex.load(repo).search(query)] == ["架空の選別"]
    assert [row[4] for row in project(doc).actions] == ["add_to_hand", "special_summon"]


def test_search_hit_shows_tagged_parts() -> None:
    repo = InMemoryIRRepository([monster(307, "架空の戦闘", {"効果"}, "地属性", "戦士族", level=4)])
    doc = CardEffectIR.model_validate(
        {
            "cid": 307,
            "source_hash": "h" * 64,
            "effects": [
                {
                    "label": "1",
                    "kind": "quick",
                    "events": [{"event": "battle_timing", "subject": {"ref": "self"}}],
                    "actions": [{"verb": "change_atk_def", "stat": "atk", "amount": 1000}],
                    "annotations": [{"pattern": "battle_timing_point"}],
                }
            ],
        }
    )
    repo.save_ir(doc, status="extracted", extractor_version="v", model="m")
    query = RoleQuery.model_validate({"effect": {"event": {"event": "battle_timing"}}})
    (hit,) = IRIndex.load(repo).search(query)
    assert any(
        r.rule == "undetermined_parts" and r.right == "battle_timing_point" for r in hit.reasons
    )
