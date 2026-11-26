"""Ranking of match hits (rank.py) and the side / zone checks of matching (no real card text)."""

from typing import Any

from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.query import IRIndex, PartRef
from ocg_card_db.ir.rank import Ranker, _reachable
from ocg_card_db.ir.repository import InMemoryIRRepository
from tests.unit.ir.scenario import cid_of, index, monster, spell

MONSTER = {"op": "card_type", "values": ["monster"]}


def _index(cards: list[Any], irs: dict[int, dict[str, Any]]) -> IRIndex:
    repo = InMemoryIRRepository(cards)
    for cid, data in irs.items():
        ir = CardEffectIR.model_validate({"cid": cid, "source_hash": "h" * 64, **data})
        repo.save_ir(ir, status="extracted", extractor_version="v", model="m")
    return IRIndex.load(repo)


def _discard_self() -> dict[str, Any]:
    return {
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "zones": ["hand"],
                "costs": [{"verb": "discard", "object": {"ref": "self"}, "from_zones": ["hand"]}],
                "actions": [{"verb": "draw"}],
            }
        ]
    }


def _revive(filter_: dict[str, Any], *, controller: str = "self", conditions: int = 0) -> Any:
    return {
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "conditions": [{"kind": "other", "note": f"c{i}"} for i in range(conditions)],
                "actions": [
                    {
                        "verb": "special_summon",
                        "from_zones": ["gy"],
                        "object": {"filter": filter_, "controller": controller, "zones": ["gy"]},
                    }
                ],
            }
        ]
    }


CARDS = [
    monster(1, "幻月の使い", {"効果"}, "光属性", "天使族", level=4),
    spell(2, "幻月の帰還"),
    spell(3, "汎用の蘇生"),
    spell(4, "相手の蘇生"),
    monster(5, "幻月の竜", {"効果", "シンクロ"}, "光属性", "ドラゴン族", level=5),
    spell(6, "山札の除外"),
]
IRS: dict[int, dict[str, Any]] = {
    1: _discard_self(),
    2: _revive({"op": "and", "args": [{"op": "archetype", "name": "幻月"}, MONSTER]}),
    3: _revive(MONSTER, conditions=2),
    4: _revive(MONSTER, controller="opponent"),
    5: {
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "events": [{"event": "banished", "subject": {"ref": "self"}}],
                "actions": [{"verb": "draw"}],
            }
        ]
    },
    6: {
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "costs": [
                    {"verb": "banish", "from_zones": ["deck"], "object": {"filter": MONSTER}}
                ],
                "actions": [{"verb": "draw"}],
            }
        ]
    },
}


def test_own_gy_card_is_not_used_by_effects_on_the_opponents_gy() -> None:
    idx = _index(CARDS, IRS)
    names = {h.card_name for h in idx.consumers_of(PartRef(1, "1", "cost:1"))}
    assert "汎用の蘇生" in names and "幻月の帰還" in names
    assert "相手の蘇生" not in names


def test_extra_deck_monster_is_never_banished_from_the_deck() -> None:
    idx = _index(CARDS, IRS)
    names = {h.card_name for h in idx.producers_for(PartRef(5, "1", "event"))}
    assert "山札の除外" not in names


def test_archetype_link_and_ease_order_the_hits() -> None:
    idx = _index(CARDS, IRS)
    ref = PartRef(1, "1", "cost:1")
    ranked = Ranker(idx).rank_match(ref, idx.consumers_of(ref))
    order = [r.hit.card_name for r in ranked]
    assert order.index("幻月の帰還") < order.index("汎用の蘇生")
    top = ranked[0]
    assert top.hit.card_name == "幻月の帰還"
    assert any(name == "link" for name, _, _ in top.signals)


def test_context_link_raises_a_hit() -> None:
    idx = _index(CARDS, IRS)
    ranker = Ranker(idx)
    ref = PartRef(1, "1", "cost:1")
    plain = ranker.rank(idx.consumers_of(ref))
    with_context = ranker.rank(idx.consumers_of(ref), context=[5])
    score = {r.hit.card_name: r.score for r in plain}
    boosted = {r.hit.card_name: r.score for r in with_context}
    assert boosted["幻月の帰還"] > score["幻月の帰還"]  # 幻月 links to the context card
    assert boosted["汎用の蘇生"] == score["汎用の蘇生"]


def test_reachable_sums() -> None:
    assert _reachable([4, 4, 1], 5, 1, 2)
    assert not _reachable([4, 4], 5, 1, 2)
    assert _reachable([1, 1, 2], 4, 3, 3)
    assert not _reachable([1, 1, 2], 4, 1, 2)


def test_summonable_from_context_cards() -> None:
    idx = index()
    ranker = Ranker(idx)
    knight, storm = cid_of("架空騎士"), cid_of("架空嵐")
    # Lv1 tuner + Lv4 non-tuner = Lv5 generic synchro
    assert ranker.summonable(knight, [cid_of("架空精"), cid_of("架空月の使い")])
    assert not ranker.summonable(knight, [cid_of("架空精")])  # no non-tuner
    # two copies of a Lv5 monster make a Rank 5 Xyz
    assert ranker.summonable(storm, [cid_of("架空の分身")])
    assert not ranker.summonable(storm, [cid_of("架空月の使い")])
    assert ranker.summonable(cid_of("架空月の使い"), [knight]) is None  # no material spec


def test_active_restriction_lowers_cards_it_forbids() -> None:
    from ocg_card_db.ir.rank import active_restrictions

    idx = index()
    ranker = Ranker(idx)
    # 架空の分身 ③ (scenario) limits special summons to WIND / EARTH for the turn.
    restrictions = active_restrictions(idx, ["架空の分身:3"])
    assert restrictions
    assert ranker.violates(restrictions[0], cid_of("架空騎士")) is True  # FIRE
    assert ranker.violates(restrictions[0], cid_of("架空嵐")) is False  # EARTH
    assert ranker.violates(restrictions[0], cid_of("架空蘇生")) is False  # a spell
    ref = PartRef(cid_of("架空精"), "3", "event")
    hits = idx.simultaneous_with(ref)
    plain = {r.hit.card_name: r.score for r in ranker.rank_match(ref, hits)}
    locked = {
        r.hit.card_name: r.score for r in ranker.rank_match(ref, hits, restrictions=restrictions)
    }
    assert locked["架空騎士"] < plain["架空騎士"]
