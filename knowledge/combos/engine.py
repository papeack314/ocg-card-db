"""Replay saved routes in ocgsim, with provisional cards that its sources do not have yet.

    python3 knowledge/combos/engine.py home  イビルツイン
    python3 knowledge/combos/engine.py check イビルツイン

``home`` copies the current data of ocgsim to ``tmp/ocgsim-home/<deck>`` and adds the cards in
``<deck>/engine/provisional`` to the copy; the original data is never changed. ``check`` replays
the routes listed in ``routes.toml`` (``engine = [[scenario, route], ...]``; a third item names a
file of choice numbers to start from).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
HOMES = ROOT.parent.parent / "tmp" / "ocgsim-home"
DATAS = (
    "id",
    "alias",
    "setcode",
    "type",
    "atk",
    "def",
    "level",
    "race",
    "attribute",
)


def source_home() -> Path:
    default = Path.home() / ".local" / "share" / "ocg-simulator-cli"
    return Path(os.environ.get("OCGSIM_HOME", default))


def make_home(deck: str) -> Path:
    provisional = ROOT / deck / "engine" / "provisional"
    source, target = source_home(), HOMES / deck
    version = json.loads((source / "current.json").read_text(encoding="utf-8"))["version"]
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source / "versions" / version, target / "versions" / version)
    shutil.copy(source / "current.json", target / "current.json")
    with (provisional / "cards.toml").open("rb") as f:
        cards = tomllib.load(f)["card"]
    scripts = target / "versions" / version / "scripts" / "official"
    with sqlite3.connect(target / "versions" / version / "cards.sqlite") as db:
        for card in cards:
            if db.execute("SELECT 1 FROM datas WHERE id = ?", (card["id"],)).fetchone():
                raise SystemExit(f"番号が重なっている: {card['id']} {card['name']}")
            marks = ", ".join("?" * len(DATAS))
            db.execute(f"INSERT INTO datas VALUES ({marks})", [card[c] for c in DATAS])
            db.execute("INSERT INTO texts VALUES (?, ?)", (card["id"], card["name"]))
            shutil.copy(provisional / f"c{card['id']}.lua", scripts)
    db.close()
    return target


def replay(deck: str, scenario: str, route: str, moves: str = "") -> dict[str, Any]:
    """Replay ``route``; with ``moves`` (a file of choice numbers) it starts after those choices.

    The numbers are for a choice that no line of a route file can pick: a label that is contained in
    another label of the same decision (two monsters, when three including them can also be chosen).
    """
    folder = ROOT / deck / "engine"
    command = ["ocgsim", "route", str(folder / scenario), str(folder / route)]
    if moves:
        command += ["--moves", (folder / moves).read_text(encoding="utf-8").strip()]
    home = HOMES / deck
    if home.exists():
        command += ["--home", str(home)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"ocgsim の失敗 ({route}): {done.stdout}{done.stderr}")
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def check(deck: str) -> None:
    if (ROOT / deck / "engine" / "provisional").exists() and not (HOMES / deck).exists():
        raise SystemExit(f"先に `engine.py home {deck}` で仮のカードを入れた保存場所を作る")
    with (ROOT / deck / "routes.toml").open("rb") as f:
        routes = tomllib.load(f)
    bad = 0
    for item in routes.values():
        for scenario, route, *moves in item.get("engine", []):
            status = replay(deck, scenario, route, *moves)["status"]
            bad += status != "completed"
            print(f"{'OK ' if status == 'completed' else 'NG '} {route}: {status}")
    if bad:
        raise SystemExit(f"最後まで通らないルート: {bad}本")


def main() -> None:
    parser = argparse.ArgumentParser(description="保存したルートをエンジンで再生する")
    parser.add_argument("command", choices=("home", "check"))
    parser.add_argument("deck", help="knowledge/combos/ のフォルダ名")
    args = parser.parse_args()
    if args.command == "home":
        print(make_home(args.deck))
    else:
        check(args.deck)


if __name__ == "__main__":
    main()
