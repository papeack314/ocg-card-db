"""Combo search on the simplified model of a deck (``<deck>/model.py``).

    python3 knowledge/combos/search.py best  イビルツイン --hand KS,DR
    python3 knowledge/combos/search.py best  イビルツイン --hand KS,DR,DR,DR,DR --draws fw
    python3 knowledge/combos/search.py hits  イビルツイン E
    python3 knowledge/combos/search.py check イビルツイン
    python3 knowledge/combos/search.py hands イビルツイン --seeds 0-50 --out tmp/hands.csv
    python3 knowledge/combos/search.py combos ピィニャ --size 2 --out tmp/combos.csv
    python3 knowledge/combos/search.py table knowledge/combos/イビルツイン/hands.csv tmp/hands.csv

Every number is a lower bound: the beam search can miss a better line, so widen it (``--width``,
``--seconds``) before concluding that something is impossible, and compare decks or settings only
after searching them equally hard. Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import itertools
import os
import random
import statistics
import sys
import time
import tomllib
from collections.abc import Iterable
from multiprocessing import Pool
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parent
DECK_SIZE, HAND_SIZE = 40, 5
State = Any
FIELDS = ("build", "lock", "seed", "hand", "open", "ash", "imperm", "worst")
COLUMNS = {
    "open": "何も受けない",
    "ash": "うらら",
    "imperm": "泡影/ヴェーラー",
    "worst": "2つの悪いほう",
}


class Found(NamedTuple):
    value: float
    parts: tuple[str, ...]
    steps: list[str]
    state: State


def load_model(deck: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("combo_model", ROOT / deck / "model.py")
    if spec is None or spec.loader is None:
        raise SystemExit(f"モデルがありません: {ROOT / deck / 'model.py'}")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    return model


def load_routes(deck: str) -> dict[str, dict[str, Any]]:
    with (ROOT / deck / "routes.toml").open("rb") as f:
        return tomllib.load(f)


def _unwind(path: Any) -> list[str]:
    out = []
    while path:
        path, label = path
        out.append(label)
    return [x for x in reversed(out) if x]


def beam(
    model: ModuleType,
    start: State,
    width: int,
    seconds: float,
    depth: int = 45,
    count: int | None = None,
    count_max: int = 12,
) -> tuple[Found, dict[int, Found]]:
    """Beam search from ``start``.

    With ``count`` (0 = フワロス, 1 = 増殖するG) the beam is kept per number of draws, and the
    second result holds the best board for each number.
    """
    t0 = time.monotonic()
    frontier: list[tuple[State, Any]] = [(start, ())]
    seen = {model.key(start)}
    best: tuple[float, tuple[str, ...], Any, State] = (-1.0, (), (), start)
    per: dict[int, tuple[float, tuple[str, ...], Any, State]] = {}

    def record(state: State, path: Any) -> float:
        nonlocal best
        v, parts = model.evaluate(state)
        if not model.pending(state):
            item = (v, parts, path, state)
            if v > best[0]:
                best = item
            if count is not None:
                c = model.counters(state)[count]
                if c not in per or v > per[c][0]:
                    per[c] = item
        return float(v)

    record(start, ())
    for _ in range(depth):
        groups: dict[int, list[tuple[float, State, Any]]] = {}
        for state, path in frontier:
            for ns, label in model.successors(state):
                c = model.counters(ns)[count] if count is not None else 0
                h = model.key(ns)
                if c > count_max or h in seen:
                    continue
                seen.add(h)
                np = (path, label)
                groups.setdefault(c, []).append((model.potential(ns, record(ns, np)), ns, np))
            if time.monotonic() - t0 > seconds:
                break
        if not groups or time.monotonic() - t0 > seconds:
            break
        frontier = []
        for group in groups.values():
            group.sort(key=lambda x: -x[0])
            frontier += [(s, p) for _, s, p in group[:width]]

    def found(item: tuple[float, tuple[str, ...], Any, State]) -> Found:
        return Found(item[0], item[1], _unwind(item[2]), item[3])

    return found(best), {c: found(x) for c, x in sorted(per.items())}


def replay(
    model: ModuleType, start: State, steps: Iterable[str], value: float = 0
) -> tuple[list[str], list[State]]:
    """Follow ``steps`` (prefixes of labels); optional triggers that are not listed are declined.

    Returns the full labels and the states before each of them plus the last one.
    """
    path = [x for x in steps if x]
    dead: set[tuple[Any, int]] = set()

    def go(state: State, i: int, labels: list[str], states: list[State]) -> Any:
        if (model.key(state), i) in dead:
            return None
        if i == len(path) and not model.pending(state) and model.evaluate(state)[0] >= value:
            return labels, states
        options = model.successors(state)
        if i < len(path):
            for ns, label in options:
                if label.startswith(path[i]) and (
                    r := go(ns, i + 1, [*labels, label], [*states, ns])
                ):
                    return r
        for ns, label in options:
            if label == "" and (r := go(ns, i, labels, [*states[:-1], ns])):
                return r
        dead.add((model.key(state), i))
        return None

    result = go(start, 0, [], [start])
    if result is None:
        raise LookupError("手順を再生できない")
    labels, states = result
    return labels, states


def hits(model: ModuleType, labels: list[str], states: list[State]) -> list[tuple[int, str, State]]:
    """Every place where one hand trap can stop the route: [(step, trap, state after it)]."""
    out = []
    for i, label in enumerate(labels):
        for trap, state in model.negated(states[i], label).items():
            out.append((i, trap, state))
    for i, state in enumerate(states):
        after = model.nibiru(state)
        if after is not None:
            out.append((i - 1, "ニビル", after))
    return out


# ---- commands. Worker processes load the model themselves.
_model: ModuleType


def weights(args: argparse.Namespace) -> dict[str, float]:
    """Other weights of the model, from ``--weight NAME=VALUE`` (passed to ``configure``)."""
    return {k: float(v) for k, v in (w.split("=", 1) for w in args.weight)}


def _init(deck: str, lock: float | None, count: str, other: dict[str, float]) -> None:
    global _model
    _model = load_model(deck)
    _model.configure(lock=lock, count=count, **other)


def _pool(args: argparse.Namespace, count: str = "") -> Any:
    # Leave one core free: the searches are limited by time, so an overloaded machine lowers them.
    n = args.jobs or max(1, (os.cpu_count() or 2) - 1)
    return Pool(n, initializer=_init, initargs=(args.deck, args.lock, count, weights(args)))


def _show(model: ModuleType, f: Found) -> None:
    fw, g, n = model.counters(f.state)
    print(
        f"妨害 {f.value}  フワロス {fw}枚・増殖するG {g}枚・召喚 {n}回  {model.describe(f.state)}"
    )
    print("  内訳:", " → ".join(f.parts))
    for i, label in enumerate(f.steps, 1):
        print(f"  {i:2d} {label}")


def cmd_best(args: argparse.Namespace) -> None:
    model = load_model(args.deck)
    model.configure(lock=args.lock, count=args.draws or "", **weights(args))
    start = model.initial(args.hand.split(","), args.build or model.DEFAULT_BUILD)
    count = {"fw": 0, "g": 1}.get(args.draws)
    best, per = beam(model, start, args.width, args.seconds, count=count)
    if count is None:
        _show(model, best)
        return
    top = -1.0
    for c, f in per.items():
        if f.value > top:
            top = f.value
            print(f"== {c}枚引かせる")
            _show(model, f)


def _hit_job(job: tuple[int, str, State, int, float]) -> tuple[int, str, float]:
    i, trap, state, width, seconds = job
    return i, trap, beam(_model, state, width, seconds)[0].value


def cmd_hits(args: argparse.Namespace) -> None:
    """Value left after one hand trap at each step of a saved route.

    The hand is filled up to five cards with ``DR``: the cards beside the starter can pay a discard.
    """
    route = load_routes(args.deck)[args.route]
    model = load_model(args.deck)
    model.configure(lock=args.lock, **weights(args))
    hand = route["hand"] + ["DR"] * (HAND_SIZE - len(route["hand"]))
    start = model.initial(hand, args.build or route.get("build", model.DEFAULT_BUILD))
    labels, states = replay(model, start, route["steps"])
    value = model.evaluate(states[-1])[0]
    jobs = [(i, t, s, args.width, args.seconds) for i, t, s in hits(model, labels, states)]
    with _pool(args) as p:
        done = p.map(_hit_job, jobs, chunksize=1)
    worst: dict[str, float] = {}
    for _, trap, v in done:
        worst[trap] = min(worst.get(trap, value), v)
    print(f"{args.route}: 妨害 {value}、1枚受けた後の最小", worst)
    for i, label in enumerate(labels):
        print(f"  {i + 1:2d} {label} ", " ".join(f"{t}→{v}" for j, t, v in done if j == i))


def cmd_check(args: argparse.Namespace) -> None:
    """Replay every saved route and compare it with the recorded numbers."""
    model = load_model(args.deck)
    bad = 0
    for name, route in load_routes(args.deck).items():
        start = model.initial(route["hand"], route.get("build", model.DEFAULT_BUILD))
        labels, states = replay(model, start, route["steps"])
        value, fw = model.evaluate(states[-1])[0], model.counters(states[-1])[0]
        ok = (value, fw) == (route["value"], route["fuwalos"])
        bad += not ok
        print(f"{'OK ' if ok else 'NG '} {name}: 妨害 {value}、フワロス {fw}枚、{len(labels)}手")
    if bad:
        raise SystemExit(f"記録と違うルート: {bad}本")


def sample_hand(model: ModuleType, build: str, seed: int) -> list[str]:
    deck = [k for k, n in model.BUILDS[build].items() for _ in range(n)]
    deck += ["DR"] * (DECK_SIZE - len(deck))
    return random.Random(seed).sample(deck, HAND_SIZE)


def _candidates(
    model: ModuleType, start: State, width: int, scale: int = 1
) -> list[tuple[float, list[str]]]:
    """Good routes of different shapes, not only the largest board.

    The route that survives a hand trap best is often not the one with the largest board, so keep
    the best route for each combination of opening and value.
    """
    t0 = time.monotonic()
    frontier: list[tuple[State, Any]] = [(start, ())]
    seen = {model.key(start)}
    keep: dict[tuple[tuple[str, ...], float], list[str]] = {}
    for _ in range(28):
        cand = []
        for state, path in frontier:
            for ns, label in model.successors(state):
                h = model.key(ns)
                if h in seen:
                    continue
                seen.add(h)
                np = (path, label)
                v = model.evaluate(ns)[0]
                if v >= 1 and not model.pending(ns):
                    steps = _unwind(np)
                    k = (tuple(steps[:5]), v)
                    if k not in keep or len(steps) < len(keep[k]):
                        keep[k] = steps
                cand.append((model.potential(ns, v), ns, np))
        if not cand or time.monotonic() - t0 > 6 * scale:
            break
        cand.sort(key=lambda x: -x[0])
        frontier = [(s, p) for _, s, p in cand[:width]]
    by_value: dict[float, list[list[str]]] = {}
    for (_, v), steps in keep.items():
        by_value.setdefault(v, []).append(steps)
    out: list[tuple[float, list[str]]] = []
    for v in sorted(by_value, reverse=True):
        if v >= max(by_value) - 3:
            out += [(v, x) for x in sorted(by_value[v], key=len)[:8]]
    return out[: 44 * scale]


def _hand_job(job: tuple[str, int, float]) -> dict[str, Any]:
    """Best value left for one random hand: open, and after one hand trap at the worst place."""
    build, seed, seconds = job
    hand = sample_hand(_model, build, seed)
    return {"build": build, "seed": seed, "hand": " ".join(hand), **_measure(build, hand, seconds)}


def _measure(build: str, hand: list[str], seconds: float, scale: int = 1) -> dict[str, float]:
    """open / ash / imperm / worst of ``hand``: the value left after one hand trap at the worst
    place, for the route that keeps the most. ``scale`` widens every search by that factor."""
    m, t0 = _model, time.monotonic()
    start = m.initial(hand, build)
    wide = beam(m, start, 600 * scale, seconds / 2, depth=32)[0]
    routes = [(wide.value, wide.steps), *_candidates(m, start, 60 * scale, scale)]
    quick: dict[Any, float] = {}
    sure: dict[Any, float] = {}
    after: dict[Any, State] = {}
    traps = {"ash": "うらら", "imperm": "泡影/ヴェーラー"}
    found = []
    for value, steps in routes:
        try:
            labels, states = replay(m, start, steps, value)
        except LookupError:
            continue
        places: dict[str, list[Any]] = {t: [] for t in traps.values()}
        for _, trap, state in hits(m, labels, states):
            if trap in places:
                k = m.key(state)
                after[k] = state
                if k not in quick:
                    quick[k] = beam(m, state, 30 * scale, 1.2 * scale, depth=26)[0].value
                places[trap].append(k)
        found.append((value, places))

    def rough(r: tuple[float, dict[str, list[Any]]], trap: str) -> float:
        return min([r[0], *(sure.get(k, quick[k]) for k in r[1][trap])])

    def fine(r: tuple[float, dict[str, list[Any]]], trap: str) -> float:
        """Search again, wider, from the place that decides the minimum until it stops moving."""
        for _ in range(6):
            places = r[1][trap]
            k = min(places, key=lambda k: sure.get(k, quick[k]), default=None)
            late = time.monotonic() - t0 > 2 * seconds * scale
            if k is None or k in sure or quick[k] >= r[0] or late:
                break
            sure[k] = max(quick[k], beam(m, after[k], 250 * scale, 2.5 * scale, depth=32)[0].value)
        return rough(r, trap)

    row: dict[str, Any] = {"open": max([v for v, _ in routes], default=0.0)}
    for col, group in (("imperm", ["imperm"]), ("ash", ["ash"]), ("worst", ["ash", "imperm"])):
        names = [traps[g] for g in group]
        top = sorted(found, key=lambda r: (-min(rough(r, n) for n in names), -r[0]))[: 4 * scale]
        row[col] = max([0.0, *(min(fine(r, n) for n in names) for r in top)])
    return row


def cmd_hands(args: argparse.Namespace) -> None:
    lo, hi = map(int, args.seeds.split("-"))
    model = load_model(args.deck)
    model.configure(lock=args.lock, **weights(args))
    build = args.build or model.DEFAULT_BUILD
    with _pool(args) as p:
        rows = p.map(_hand_job, [(build, s, args.seconds) for s in range(lo, hi)], chunksize=1)
    for r in rows:
        r["lock"] = model.W_LOCK
    if args.out:
        out = Path(args.out)
        new = not out.exists()
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, FIELDS, lineterminator="\n")
            if new:
                w.writeheader()
            w.writerows(rows)
    print_table(merge(rows))


def combo_hands(model: ModuleType, build: str, size: int) -> list[tuple[str, ...]]:
    """Every combination of ``size`` cards of the build (as many copies as it has)."""
    counts = model.BUILDS[build]
    kinds = [k for k, n in counts.items() if n]
    out = []
    for combo in itertools.combinations_with_replacement(kinds, size):
        if all(combo.count(k) <= counts[k] for k in set(combo)):
            out.append(combo)
    return out


def _combo_job(job: tuple[str, tuple[str, ...], float, int]) -> dict[str, Any]:
    build, cards, seconds, scale = job
    hand = [*cards, *["DR"] * (HAND_SIZE - len(cards))]
    return {"build": build, "cards": " ".join(cards), **_measure(build, hand, seconds, scale)}


def minimal(
    values: dict[tuple[str, ...], dict[str, float]], column: str, at_least: float
) -> list[tuple[str, ...]]:
    """The combinations that keep ``at_least`` in ``column``, without a smaller one that does.

    A hand can always play the line of a part of it, so a combination counts as reaching the value
    when any measured part of it does (the search of a larger hand may miss that line).
    """

    def parts(c: tuple[str, ...]) -> Iterable[tuple[str, ...]]:
        for n in range(1, len(c)):
            yield from set(itertools.combinations(c, n))

    def best(c: tuple[str, ...]) -> float:
        return max([values[c][column], *(values[p][column] for p in parts(c) if p in values)])

    hit = {c for c in values if best(c) >= at_least}
    return sorted(
        (c for c in hit if not any(p in hit for p in parts(c))), key=lambda c: (len(c), c)
    )


def cmd_combos(args: argparse.Namespace) -> None:
    """Measure every combination of ``--size`` cards (the rest of the hand is DR)."""
    model = load_model(args.deck)
    model.configure(lock=args.lock, **weights(args))
    build = args.build or model.DEFAULT_BUILD
    jobs = [(build, c, args.seconds, args.scale) for c in combo_hands(model, build, args.size)]
    with _pool(args) as p:
        rows = p.map(_combo_job, jobs, chunksize=1)
    if args.out:
        out = Path(args.out)
        new = not out.exists()
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["build", "cards", *COLUMNS], lineterminator="\n")
            if new:
                w.writeheader()
            w.writerows(rows)
    print("| 手札 | " + " | ".join(COLUMNS.values()) + " |\n|---" * (len(COLUMNS) + 1) + "|")
    for r in sorted(rows, key=lambda r: (-r["worst"], -r["ash"], -r["imperm"])):
        print(f"| {r['cards']} | " + " | ".join(f"{r[c]:g}" for c in COLUMNS) + " |")
    print_minimal(rows, args.at_least)


def print_minimal(rows: Iterable[dict[str, Any]], at_least: float) -> None:
    builds: dict[str, dict[tuple[str, ...], dict[str, float]]] = {}
    for r in rows:
        c = tuple(sorted(r["cards"].split()))
        old = builds.setdefault(r["build"], {}).setdefault(c, dict.fromkeys(COLUMNS, 0.0))
        for k in COLUMNS:
            old[k] = max(old[k], float(r[k]))
    for build, values in sorted(builds.items()):
        print(f"\n{build}: 2つの悪いほうで {at_least:g} 以上残る最小の組")
        for c in minimal(values, "worst", at_least):
            cells = " ".join(f"{COLUMNS[k]} {values[c][k]:g}" for k in COLUMNS)
            print(f"  {'＋'.join(c)}  {cells}")


def cmd_minimal(args: argparse.Namespace) -> None:
    rows: list[dict[str, Any]] = []
    for name in args.files:
        with open(name, encoding="utf-8") as f:
            rows += csv.DictReader(f)
    print_minimal(rows, args.at_least)


def merge(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, float], dict[int, dict[str, Any]]]:
    """Keep the better value per hand: each search gives a lower bound."""
    out: dict[tuple[str, float], dict[int, dict[str, Any]]] = {}
    for r in rows:
        group = out.setdefault((r["build"], float(r["lock"])), {})
        old = group.setdefault(int(r["seed"]), {"hand": r["hand"], **dict.fromkeys(COLUMNS, 0.0)})
        if old["hand"] != r["hand"]:
            raise SystemExit(f"同じ番号で手札が違う (構築が変わった): {r['build']} {r['seed']}")
        for c in COLUMNS:
            old[c] = max(old[c], float(r[c]))
    return out


def print_table(groups: dict[tuple[str, float], dict[int, dict[str, Any]]]) -> None:
    for (build, lock), hands in sorted(groups.items()):
        n = len(hands)
        print(f"\n{build} 封殺 {lock:g} ({n}組)\n")
        print("| | 平均 | 3以上 | 4以上 | 1未満 |\n|---|---|---|---|---|")
        for c, title in COLUMNS.items():
            x = [h[c] for h in hands.values()]
            e = 1.96 * statistics.stdev(x) / n**0.5 if n > 1 else 0.0
            share = [sum(v >= 3 for v in x), sum(v >= 4 for v in x), sum(v < 1 for v in x)]
            cells = " | ".join(f"{100 * s / n:.0f}%" for s in share)
            print(f"| {title} | {statistics.mean(x):.2f} ±{e:.2f} | {cells} |")


def cmd_table(args: argparse.Namespace) -> None:
    rows: list[dict[str, Any]] = []
    for name in args.files:
        with open(name, encoding="utf-8") as f:
            rows += csv.DictReader(f)
    print_table(merge(rows))


def main(argv: list[str] | None = None) -> None:
    sys.setrecursionlimit(5000)
    parser = argparse.ArgumentParser(description="簡易モデルで展開ルートを探す")
    sub = parser.add_subparsers(required=True)

    def command(name: str, run: Any, text: str, width: int, seconds: float) -> Any:
        p = sub.add_parser(name, help=text)
        p.set_defaults(run=run)
        p.add_argument("deck", help="knowledge/combos/ のフォルダ名")
        p.add_argument("--lock", type=float, help="封殺の重み (省略時はモデルの値)")
        p.add_argument(
            "--weight",
            action="append",
            default=[],
            metavar="NAME=VALUE",
            help="モデルのほかの重み。configure に渡す (例: caesar=2)",
        )
        p.add_argument("--jobs", type=int, help="並列の数")
        if width:
            p.add_argument("--width", type=int, default=width, help="探索の幅")
        if seconds:
            p.add_argument("--seconds", type=float, default=seconds, help="1回の探索の時間")
        return p

    p = command("best", cmd_best, "手札から作れる最大の盤面", 1500, 50)
    p.add_argument("--hand", required=True, help="手札の略号 (例: KS,DR。DR はその他の手札)")
    p.add_argument("--build")
    p.add_argument("--draws", choices=("fw", "g"), help="引かせる枚数ごとの最善を出す")
    p = command("hits", cmd_hits, "保存したルートが手札誘発を1枚受けた後の残り", 250, 3)
    p.add_argument("route")
    p.add_argument("--build")
    command("check", cmd_check, "保存したルートを再生して記録と比べる", 0, 0)
    p = command("hands", cmd_hands, "ランダムな初手の平均", 0, 16)
    p.add_argument("--build")
    p.add_argument("--seeds", default="0-50", help="初手の番号 (例: 0-50)")
    p.add_argument("--out", help="結果を書き足す CSV")
    p = command("combos", cmd_combos, "決めた枚数の組ごとに、手札誘発を受けた後の残り", 0, 16)
    p.add_argument("--build")
    p.add_argument("--size", type=int, default=2, help="組の枚数 (残りは DR)")
    p.add_argument("--scale", type=int, default=3, help="探索を広げる倍率 (hands は 1)")
    p.add_argument("--at-least", type=float, default=3, help="最小の組を出す基準")
    p.add_argument("--out", help="結果を書き足す CSV")
    p = sub.add_parser("minimal", help="combos の CSV を合わせて、最小の組を出す")
    p.set_defaults(run=cmd_minimal)
    p.add_argument("files", nargs="+")
    p.add_argument("--at-least", type=float, default=3)
    p = sub.add_parser("table", help="hands の CSV を、手札ごとの良いほうで合わせて表にする")
    p.set_defaults(run=cmd_table)
    p.add_argument("files", nargs="+")
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
