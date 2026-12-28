"""Tests of the combo search in knowledge/combos (the Evil Twin model is the example)."""

import argparse
import importlib.util
import json
import sqlite3
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

COMBOS = Path(__file__).resolve().parents[2] / "knowledge" / "combos"
DECK = "イビルツイン"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"combos_{name}", COMBOS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


search = load("search")
engine = load("engine")


@pytest.fixture
def model() -> Any:
    return search.load_model(DECK)


def board(model: Any, **parts: Any) -> Any:
    """A state with the given monsters, set cards and graveyard."""
    s = model.thaw(model.initial(["DR"]))
    s.mons = [[k, False, [], flags] for k, flags in parts.get("mons", [])]
    s.st = list(parts.get("st", []))
    s.gy = list(parts.get("gy", []))
    return s.freeze()


def test_saved_routes_keep_their_values(capsys: pytest.CaptureFixture[str]) -> None:
    search.main(["check", DECK])
    out = capsys.readouterr().out
    assert [line[:2] for line in out.splitlines()] == ["OK"] * len(search.load_routes(DECK))


def test_check_fails_when_a_recorded_value_is_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    routes = search.load_routes(DECK)
    routes["B"]["value"] = 9.0
    monkeypatch.setattr(search, "load_routes", lambda deck: routes)
    with pytest.raises(SystemExit, match="1本"):
        search.main(["check", DECK])


def test_set_challenge_counts_from_an_empty_field(model: Any) -> None:
    state = board(model, st=["CH"], gy=["EK", "EL", "LL", "LG"])
    # チャレンジ → リリートゥ② → サニー①: one draw and one destruction
    assert model.evaluate(state)[0] == 1.5


def test_empty_field_without_set_cards_is_zero(model: Any) -> None:
    assert model.evaluate(board(model, gy=["EK", "EL"]))[0] == 0


def test_monster_that_was_not_link_summoned_is_not_revived(model: Any) -> None:
    def labels(gy: list[str]) -> list[str]:
        state = board(model, mons=[("EK", "")], gy=gy)
        return [x for _, x in model.successors(state) if x.startswith("Evilキスキル②")]

    assert labels(["EL"])
    assert not labels(["EL~"])


def test_negation_ends_with_the_turn(model: Any) -> None:
    active = board(model, mons=[("GR", ""), ("EL", "")], st=["LG"], gy=["EK"])
    negated = board(model, mons=[("GR", "n"), ("EL", "n")], st=["LG"], gy=["EK"])
    assert model.evaluate(active) == model.evaluate(negated)


def test_lock_weight_is_configurable(model: Any) -> None:
    state = board(model, mons=[("GR", "")])
    assert model.evaluate(state)[0] == 2
    model.configure(lock=0)
    assert model.evaluate(state)[0] == 0


def test_caesar_can_count_two_negations(model: Any) -> None:
    # ① of シーザー has no once-per-turn limit: one negation per material
    state = board(model, mons=[("CS", "")])
    assert model.evaluate(state)[0] == 1
    model.configure(caesar=2)
    assert model.evaluate(state)[0] == 2


def test_weight_option_reaches_the_model() -> None:
    args = argparse.Namespace(weight=["caesar=2", "lock=0.5"])
    assert search.weights(args) == {"caesar": 2.0, "lock": 0.5}


def test_hand_trap_and_nibiru_states(model: Any) -> None:
    route = search.load_routes(DECK)["B"]
    labels, states = search.replay(model, model.initial(route["hand"]), route["steps"])
    places = search.hits(model, labels, states)
    assert {t for i, t, _ in places if i == 1} == {"うらら", "泡影/ヴェーラー"}
    nibiru = [i for i, t, _ in places if t == "ニビル"]
    assert nibiru and all(model.counters(states[i + 1])[2] >= 5 for i in nibiru)


def test_replay_rejects_an_impossible_step(model: Any) -> None:
    with pytest.raises(LookupError):
        search.replay(model, model.initial(["KS"]), ["グリフォンをL召喚"])


def test_beam_finds_a_strong_board_from_one_starter(model: Any) -> None:
    start = model.initial(["KS", "DR"])
    best, per = search.beam(model, start, width=60, seconds=30, count=0, count_max=5)
    assert best.value >= 5
    assert per[3].value >= 4.5
    _, states = search.replay(model, start, best.steps, best.value)
    assert model.evaluate(states[-1])[0] == best.value


def test_saved_hands_match_their_seeds(model: Any) -> None:
    rows = [x.split(",") for x in (COMBOS / DECK / "hands.csv").read_text("utf-8").splitlines()]
    assert rows[0] == list(search.FIELDS)
    assert len(rows) == 401
    for build, _, seed, hand, *_ in rows[1:]:
        assert search.sample_hand(model, build, int(seed)) == hand.split()


def test_combo_hands_respect_the_copies_in_the_build() -> None:
    fake = SimpleNamespace(BUILDS={"b": {"A": 1, "B": 2, "C": 0}})
    assert search.combo_hands(fake, "b", 2) == [("A", "B"), ("B", "B")]


def test_minimal_combinations_count_the_lines_of_their_parts() -> None:
    values = {
        ("A",): {"worst": 0.0},
        ("A", "B"): {"worst": 3.0},
        ("A", "B", "C"): {"worst": 2.0},  # reaches 3 through A+B: not minimal
        ("B", "C"): {"worst": 1.0},
        ("B", "C", "D"): {"worst": 3.5},
    }
    assert search.minimal(values, "worst", 3) == [("A", "B"), ("B", "C", "D")]


def test_merge_keeps_the_better_value_per_hand() -> None:
    row = {"build": "x", "lock": "2", "seed": "0", "hand": "KS DR"}
    a = {**row, "open": "5", "ash": "1", "imperm": "3", "worst": "1"}
    b = {**row, "open": "4", "ash": "2", "imperm": "3", "worst": "2"}
    merged = search.merge([a, b])[("x", 2.0)][0]
    assert [merged[c] for c in search.COLUMNS] == [5, 2, 3, 2]
    with pytest.raises(SystemExit):
        search.merge([a, {**b, "hand": "LS DR"}])


def test_provisional_cards_go_only_into_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    version = source / "versions" / "v1"
    (version / "scripts" / "official").mkdir(parents=True)
    (source / "current.json").write_text(json.dumps({"version": "v1"}), "utf-8")
    db = sqlite3.connect(version / "cards.sqlite")
    db.execute(f"CREATE TABLE datas ({', '.join(engine.DATAS)})")
    db.execute("CREATE TABLE texts (id, name)")
    db.commit()
    db.close()
    monkeypatch.setenv("OCGSIM_HOME", str(source))
    monkeypatch.setattr(engine, "HOMES", tmp_path / "homes")

    target = engine.make_home(DECK)

    def count(home: Path) -> int:
        c = sqlite3.connect(home / "versions" / "v1" / "cards.sqlite")
        n: int = c.execute("SELECT count(*) FROM datas").fetchone()[0]
        c.close()
        return n

    assert (count(source), count(target)) == (0, 4)
    assert len(list((target / "versions" / "v1" / "scripts" / "official").glob("c*.lua"))) == 4


def test_engine_files_of_the_routes_exist() -> None:
    folder = COMBOS / DECK / "engine"
    for route in search.load_routes(DECK).values():
        for scenario, steps, *_ in route["engine"]:
            assert json.loads((folder / scenario).read_text("utf-8"))["version"] == 1
            assert (folder / steps).read_text("utf-8").strip()
