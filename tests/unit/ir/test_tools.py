"""Agent tools (materials_for, text_search, references) on fictional cards."""

from ocg_card_db.ir.rank import active_restrictions
from ocg_card_db.ir.tools import materials_for, references, text_search
from tests.unit.ir.scenario import CARDS, cid_of, index


def test_materials_for_lists_summonable_extra_deck_monsters_first() -> None:
    idx = index()
    uses = materials_for(idx, [cid_of("架空精"), cid_of("架空月の使い")])
    by_name = {u.name: u for u in uses}
    knight = by_name["架空騎士"]  # Lv1 tuner + Lv4 = Lv5 generic synchro
    assert knight.summonable is True
    assert set(knight.usable) == {"架空精", "架空月の使い"}
    first_unsummonable = next(i for i, u in enumerate(uses) if not u.summonable)
    assert all(u.summonable for u in uses[:first_unsummonable])


def test_materials_for_marks_monsters_a_restriction_forbids() -> None:
    idx = index()
    restrictions = active_restrictions(idx, ["架空の分身:3"])  # WIND / EARTH only
    uses = materials_for(idx, [cid_of("架空精"), cid_of("架空月の使い")], restrictions=restrictions)
    knight = next(u for u in uses if u.name == "架空騎士")  # FIRE
    assert knight.restricted
    assert uses[-1].restricted  # restricted ones come last


def test_copies_let_one_card_make_an_xyz() -> None:
    idx = index()
    one = {u.name: u for u in materials_for(idx, [cid_of("架空の分身")], copies=1)}
    two = {u.name: u for u in materials_for(idx, [cid_of("架空の分身")], copies=2)}
    assert not one["架空嵐"].summonable  # one Lv5 monster is not enough for Rank 5
    assert two["架空嵐"].summonable


def test_text_search_marks_cards_without_ir() -> None:
    hits = text_search(CARDS, "架空月", with_ir={cid_of("架空月の使い")})
    names = {h.name: h.has_ir for h in hits}
    assert names["架空月の使い"] is True
    assert names["架空月の天"] is False


def test_references_finds_cards_naming_the_archetype() -> None:
    idx = index()
    refs = references(idx, cid_of("架空神"))
    assert "架空学都" in {name for name, _ in refs.referred_by}  # its condition names 「架空」
