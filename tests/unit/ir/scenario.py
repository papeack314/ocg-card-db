"""Fictional cards whose IRs mirror the shapes of the evaluation cases (no real card text)."""

from typing import Any

from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.query import IRIndex
from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository

TUNER = {"op": "monster_type", "values": ["tuner"]}
NON_TUNER = {"op": "not", "arg": TUNER}
GENERIC_SYNCHRO = {
    "method": "synchro",
    "slots": [{"filter": TUNER}, {"filter": NON_TUNER, "count": {"min": 1, "max": None}}],
}


def monster(cid: int, name: str, types: set[str], attr: str, race: str, **stats: int) -> CardRecord:
    return CardRecord(
        cid, name, "", None, "h" * 64, "monster", frozenset(types), attr, race,
        level=stats.get("level"), rank=stats.get("rank"), link=stats.get("link"),
    )  # fmt: skip


def spell(cid: int, name: str) -> CardRecord:
    return CardRecord(cid, name, "", None, "h" * 64, "spell", spell_trap_type="通常")


CARDS = [
    monster(1, "架空騎士", {"効果", "シンクロ", "チューナー"}, "炎属性", "戦士族", level=5),
    monster(2, "架空神", {"効果", "シンクロ"}, "炎属性", "アンデット族", level=5),
    monster(3, "架空精", {"効果", "チューナー"}, "炎属性", "悪魔族", level=1),
    spell(4, "架空学都"),
    monster(5, "架空竜王", {"効果", "リンク"}, "風属性", "ドラゴン族", link=4),
    monster(6, "架空竜騎士", {"効果", "シンクロ", "チューナー"}, "風属性", "ドラゴン族", level=6),
    monster(7, "架空シンクロン", {"効果", "チューナー"}, "地属性", "機械族", level=3),
    monster(8, "架空嵐", {"効果", "エクシーズ"}, "地属性", "機械族", rank=5),
    spell(9, "架空蘇生"),
    monster(10, "架空月の使い", {"効果"}, "光属性", "天使族", level=4),
    monster(11, "架空の分身", {"効果"}, "風属性", "鳥獣族", level=5),
    monster(12, "架空月の天", {"効果", "エクシーズ"}, "光属性", "天使族", rank=4),
]

IRS: dict[int, dict[str, Any]] = {
    1: {
        "summon": {"normal_summonable": False, "materials": GENERIC_SYNCHRO},
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "events": [{"event": "synchro_summoned"}],
                "actions": [
                    {"verb": "send_to_gy", "from_zones": ["deck"]},
                    {"verb": "add_to_hand", "from_zones": ["deck"], "sequence": "then"},
                ],
            }
        ],
    },
    2: {
        "summon": {"normal_summonable": False, "materials": GENERIC_SYNCHRO},
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "events": [{"event": "special_summoned"}],
                "actions": [{"verb": "change_position", "targets": True}],
            },
            {
                "label": "2",
                "kind": "trigger",
                "events": [{"event": "banished"}],
                "actions": [{"verb": "token_summon"}],
            },
        ],
    },
    3: {
        "effects": [
            {
                "label": "3",
                "kind": "trigger",
                "events": [
                    {
                        "event": "sent_to_gy_as_material",
                        "as_material_for": "synchro",
                        "cause": "material",
                    }
                ],
                "actions": [{"verb": "add_to_hand", "from_zones": ["deck"]}],
            }
        ],
    },
    4: {
        "effects": [
            {
                "label": "2",
                "kind": "ignition",
                "zones": ["field_zone"],
                "conditions": [
                    {
                        "kind": "cards_exist",
                        "subject": {"zones": ["gy"], "filter": {"op": "archetype", "name": "架空"}},
                    }
                ],
                "costs": [
                    {
                        "verb": "banish",
                        "from_zones": ["gy"],
                        "object": {
                            "filter": {"op": "monster_type", "values": ["fusion", "synchro", "xyz"]}
                        },
                    }
                ],
                "actions": [{"verb": "special_summon", "from_zones": ["extra_deck"]}],
            }
        ],
    },
    5: {
        "summon": {
            "normal_summonable": False,
            "materials": {
                "method": "link",
                "min": 2,
                "group": [{"kind": "contains", "filter": TUNER, "count": 1}],
            },
        },
        "effects": [
            {
                "label": "2",
                "kind": "continuous",
                "conditions": [
                    {
                        "kind": "self_equipped_with",
                        "subject": {"filter": {"op": "archetype", "name": "架空竜"}},
                    }
                ],
                "restrictions": [
                    {
                        "who": "opponent",
                        "kind": "cannot",
                        "action": "activate",
                        "from_zones": ["gy"],
                        "filter": {"op": "card_type", "values": ["monster"]},
                        "duration": "while_condition",
                    }
                ],
            },
            {
                "label": "3",
                "kind": "quick",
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
                "actions": [{"verb": "negate_effect", "object": {"ref": "triggering_effect"}}],
            },
        ],
    },
    6: {
        "summon": {"normal_summonable": False, "materials": GENERIC_SYNCHRO},
        "effects": [
            {
                "label": "2",
                "kind": "trigger",
                "zones": ["gy"],
                "events": [{"event": "sent_to_gy"}],
                "actions": [{"verb": "equip", "object": {"ref": "self"}, "from_zones": ["gy"]}],
            }
        ],
    },
    7: {
        "effects": [
            {
                "label": "2",
                "kind": "ignition",
                "zones": ["gy"],
                "actions": [
                    {
                        "verb": "special_summon",
                        "object": {"ref": "self"},
                        "from_zones": ["gy"],
                        "to_zone": "monster_zone",
                    }
                ],
            }
        ],
    },
    8: {
        "summon": {"normal_summonable": False, "materials": {"method": "xyz", "min": 2, "max": 2}},
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "costs": [{"verb": "detach_material"}],
                "choices": [
                    {
                        "actions": [
                            {
                                "verb": "add_to_hand",
                                "from_zones": ["deck"],
                                "object": {
                                    "filter": {
                                        "op": "and",
                                        "args": [
                                            {"op": "attribute", "values": ["地属性"]},
                                            {"op": "race", "values": ["機械族"]},
                                        ],
                                    }
                                },
                            }
                        ]
                    }
                ],
            }
        ],
    },
    9: {
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "actions": [
                    {
                        "verb": "special_summon",
                        "targets": True,
                        "controller": "either",
                        "from_zones": ["gy"],
                        "object": {"filter": {"op": "card_type", "values": ["monster"]}},
                    }
                ],
            }
        ],
    },
    10: {
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "costs": [
                    {
                        "verb": "discard",
                        "from_zones": ["hand"],
                        "object": {
                            "filter": {
                                "op": "and",
                                "args": [
                                    {"op": "archetype", "name": "架空月"},
                                    {"op": "card_type", "values": ["monster"]},
                                ],
                            }
                        },
                    }
                ],
                "actions": [{"verb": "draw", "amount": 2}],
            }
        ],
    },
    11: {
        "effects": [
            {
                "label": "2",
                "kind": "ignition",
                "zones": ["hand"],
                "actions": [
                    {"verb": "special_summon", "object": {"ref": "self"}, "from_zones": ["hand"]}
                ],
            },
            {
                "label": "3",
                "kind": "trigger",
                "events": [{"event": "special_summoned"}],
                "actions": [{"verb": "special_summon", "from_zones": ["hand", "deck", "gy"]}],
                "restrictions": [
                    {
                        "who": "self",
                        "kind": "only",
                        "action": "special_summon",
                        "filter": {"op": "attribute", "values": ["地属性", "風属性"]},
                        "duration": "this_turn",
                    }
                ],
            },
        ],
    },
    12: {"summon": {"normal_summonable": False, "materials": {"method": "xyz", "min": 2}}},
}


def repository() -> InMemoryIRRepository:
    repo = InMemoryIRRepository(CARDS)
    for cid, data in IRS.items():
        ir = CardEffectIR.model_validate({"cid": cid, "source_hash": "h" * 64, **data})
        repo.save_ir(ir, status="extracted", extractor_version="v", model="m")
    return repo


def index() -> IRIndex:
    return IRIndex.load(repository())


def cid_of(name: str) -> int:
    return next(c.cid for c in CARDS if c.name == name)
