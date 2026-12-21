"""Tests of the ピィニャ model in knowledge/combos (OCR texts of a set not yet in the database)."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

COMBOS = Path(__file__).resolve().parents[2] / "knowledge" / "combos"
DECK = "ピィニャ"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"combos_{name}", COMBOS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


search = load("search")


@pytest.fixture
def model() -> Any:
    return search.load_model(DECK)


def board(model: Any, **parts: Any) -> Any:
    """A state with the given monsters, set cards, Pendulum Zones and opponent's tokens."""
    s = model.thaw(model.initial(parts.get("hand", ["DR"])))
    s.mons = [[k, flags, list(mats)] for k, flags, mats in parts.get("mons", [])]
    s.gy = list(parts.get("gy", []))
    s.st = list(parts.get("st", []))
    s.pz = list(parts.get("pz", []))
    s.fs = parts.get("fs", "")
    s.ot = parts.get("ot", 0)
    return s.freeze()


def test_saved_routes_keep_their_values(capsys: pytest.CaptureFixture[str]) -> None:
    search.main(["check", DECK])
    out = capsys.readouterr().out
    assert [line[:2] for line in out.splitlines()] == ["OK"] * len(search.load_routes(DECK))


def test_targeting_a_pinya_monster_keeps_ash_away(model: Any) -> None:
    # ペロロ③ is chain link 2, so 灰流うらら cannot answer ポッポム① (link 1); 泡影 still can
    state = board(model, mons=[("PO", "", []), ("PE", "", [])])
    label = next(x for _, x in model.successors(state) if x.startswith("ポッポム① (ペロロを対象"))
    assert set(model.negated(state, label)) == {"泡影/ヴェーラー"}
    search_label = next(x for _, x in model.successors(state) if x.startswith("ペロロ②"))
    assert set(model.negated(state, search_label)) == {"うらら", "泡影/ヴェーラー"}


def test_veiler_on_a_pinya_monster_sets_off_its_forced_effect(model: Any) -> None:
    # ヴェーラー and 泡影 target the monster, so ペロロ③ / ラパパン③ resolve before the negation
    peroro = model.negated(board(model, mons=[("PE", "", [])]), "ペロロ② (ラパパンをサーチ)")
    assert [m[0] for m in peroro["泡影/ヴェーラー"][5]] == ["PE", "TK"]
    assert [m[0] for m in peroro["うらら"][5]] == ["PE"]
    rapapan = model.negated(board(model, mons=[("RA", "", [])]), "ラパパン② (プラネットをサーチ)")
    assert rapapan["泡影/ヴェーラー"][12] == 1


def test_pupupunicore_on_the_field_stops_a_hand_trap(model: Any) -> None:
    # ② rewrites うらら into "destroy 1 token": the search resolves; a material and a token go
    mons = [("PE", "", []), ("PX", "", ["PU", "PO"]), ("TK", "", [])]
    after = model.negated(board(model, mons=mons), "ペロロ② (ラパパンをサーチ)")["うらら"]
    assert "RA" in after[0]
    assert sorted(m[0] for m in after[5]) == ["PE", "PX"]
    assert [len(m[2]) for m in after[5] if m[0] == "PX"] == [1]
    # 泡影 is a trap: from the hand while the opponent controls no card, and nothing stops it
    veiler = model.negated(board(model, mons=mons), "ペロロ② (ラパパンをサーチ)")
    assert "RA" not in veiler["泡影/ヴェーラー"][0]
    veiler = model.negated(board(model, mons=mons, ot=1), "ペロロ② (ラパパンをサーチ)")
    assert "RA" in veiler["泡影/ヴェーラー"][0]


def test_nibiru_is_stopped_by_a_negate_on_the_field(model: Any) -> None:
    state = model.thaw(board(model, mons=[("PX", "", ["PU", "PO"]), ("TK", "", [])], ot=1))
    state.nsum = 5
    after = model.nibiru(state.freeze())
    assert sorted(m[0] for m in after[5]) == ["PX"]
    assert after[12] == 1
    alone = model.thaw(board(model, mons=[("PX", "", ["PU", "PO"])]))
    alone.nsum = 5
    assert [m[0] for m in model.nibiru(alone.freeze())[5]] == ["NB"]


def test_rewritten_effects_take_our_tokens_before_parade(model: Any) -> None:
    # the opponent chooses which token the effect rewritten by プププニコール② destroys
    one = board(model, mons=[("PX", "", ["PU"]), ("PR", "", []), ("TK", "", [])])
    two = board(model, mons=[("PX", "", ["PU"]), ("PR", "", []), ("TK", "", []), ("TK", "", [])])
    assert model.evaluate(one)[0] == 1
    assert model.evaluate(two)[0] == 2


def test_pupupunicore_needs_a_token_on_the_field(model: Any) -> None:
    # ② can only be activated while a 幸せの欠片トークン is on the field (ocgsim script)
    assert model.evaluate(board(model, mons=[("PX", "", ["PU", "PE"])]))[0] == 0
    assert model.evaluate(board(model, mons=[("PX", "", ["PU", "PE"])], ot=1))[0] == 1
    assert model.evaluate(board(model, mons=[("PX", "", ["PU", "PE"])], ot=3))[0] == 2


def test_circle_fuses_with_only_the_opponents_tokens(model: Any) -> None:
    # ② needs a token among the materials, ours or the opponent's (ocgsim script)
    state = board(model, gy=["CI"], mons=[("PU", "", [])], ot=1)
    moves = {x: after for after, x in model.successors(state)}
    assert "サークル② (プニコール＋相手のトークン1体でパーティー)" in moves
    nothing = board(model, gy=["CI"], mons=[("PU", "", [])])
    assert not any(x.startswith("サークル②") for _, x in model.successors(nothing))


def test_opponents_tokens_count_only_with_the_fill_weight(model: Any) -> None:
    full = board(model, mons=[("PX", "", ["PU"])], ot=5)
    value, parts = model.evaluate(full)
    assert value == 1
    assert "(相手のメインモンスターゾーンが全て埋まる)" in parts
    model.configure(fill=10)
    try:
        assert model.evaluate(full)[0] == 51
    finally:
        model.configure(fill=0)


def test_dive_needs_a_token_but_keeps_it(model: Any) -> None:
    assert model.evaluate(board(model, st=["DV"]))[0] == 0
    state = board(model, st=["DV"], mons=[("PT", "", []), ("TK", "", [])])
    assert model.evaluate(state)[0] == 2


def test_punicole_places_a_face_down_pendulum_monster_only_if_allowed(model: Any) -> None:
    state = board(model, hand=["RA"], mons=[("PU", "", [])])

    def placed() -> bool:
        return any(
            "PR" in model.thaw(s).pz
            for s, x in model.successors(state)
            if x.startswith("ラパパン①")
        )

    assert placed()
    model.configure(facedown=0)
    assert not placed()


def test_pendulum_summon_needs_both_scales(model: Any) -> None:
    hand = ["PO", "PE"]
    both = board(model, hand=hand, pz=["PT", "PR"])
    one = board(model, hand=hand, pz=["PT"])
    assert any(x.startswith("P召喚") for _, x in model.successors(both))
    assert not any(x.startswith("P召喚") for _, x in model.successors(one))


def test_engine_files_of_the_routes_exist() -> None:
    folder = COMBOS / DECK / "engine"
    for route in search.load_routes(DECK).values():
        for scenario, steps, *moves in route["engine"]:
            assert json.loads((folder / scenario).read_text("utf-8"))["version"] == 1
            assert (folder / steps).read_text("utf-8").strip()
            for name in moves:
                numbers = (folder / name).read_text("utf-8").strip().split(",")
                assert all(x.isdigit() for x in numbers)
