"""引いたカードの中に、指定した組のカードが何枚あるかの確率を、多変量超幾何分布で厳密に計算する。

例: 40枚のデッキから最初の5枚で、手札誘発 (9枚) を1枚以上引く確率と、2枚以上引く確率。

    python hand_odds.py --deck 40 --seen 5 --group 誘発=9 --cond "誘発>=1" --cond "誘発>=2"

組は何個でも指定できる。条件は「組>=n」「組<=n」「組==n」「組>n」「組<n」で、
「A+B>=2」のように組の和も使える。「&」で条件をつなぐと「かつ」になる。
--seen を複数指定すると、見た枚数ごとに表にする (1ターン目に何枚か引く場合)。
--dist を付けると、各組の枚数の分布も出す。
"""

from __future__ import annotations

import argparse
import itertools
import re
from collections.abc import Callable
from math import comb

_ATOM = re.compile(r"^\s*([^<>=!]+?)\s*(>=|<=|==|>|<)\s*(\d+)\s*$")
_OPS: dict[str, Callable[[int, int], bool]] = {
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
}


def parse_group(text: str) -> tuple[str, int]:
    name, _, count = text.partition("=")
    if not name or not count.isdigit():
        raise argparse.ArgumentTypeError(f"組は 名前=枚数 で書く: {text}")
    return name.strip(), int(count)


def parse_cond(text: str, names: set[str]) -> Callable[[dict[str, int]], bool]:
    atoms = []
    for part in text.split("&"):
        m = _ATOM.match(part)
        if not m:
            raise SystemExit(f"条件を読めない: {part!r}")
        terms = [t.strip() for t in m.group(1).split("+")]
        unknown = [t for t in terms if t not in names]
        if unknown:
            raise SystemExit(f"組にない名前: {unknown}")
        atoms.append((terms, _OPS[m.group(2)], int(m.group(3))))

    def check(hand: dict[str, int]) -> bool:
        return all(op(sum(hand[t] for t in terms), n) for terms, op, n in atoms)

    return check


def outcomes(deck: int, seen: int, groups: dict[str, int]) -> list[tuple[dict[str, int], float]]:
    """見た枚数 seen の中の、組ごとの枚数の全ての組み合わせと、その確率。"""
    rest = deck - sum(groups.values())
    if rest < 0:
        raise SystemExit("組の枚数の合計がデッキの枚数を超えている")
    total = comb(deck, seen)
    names = list(groups)
    result = []
    for counts in itertools.product(*(range(min(groups[n], seen) + 1) for n in names)):
        k = sum(counts)
        if k > seen or seen - k > rest:
            continue
        ways = comb(rest, seen - k)
        for n, c in zip(names, counts, strict=True):
            ways *= comb(groups[n], c)
        result.append((dict(zip(names, counts, strict=True)), ways / total))
    return result


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--deck", type=int, default=40, help="デッキの枚数 (既定 40)")
    p.add_argument("--seen", type=int, action="append", required=True, help="見た枚数 (複数可)")
    p.add_argument("--group", type=parse_group, action="append", required=True, help="名前=枚数")
    p.add_argument("--cond", action="append", default=[], help="条件 (複数可)")
    p.add_argument("--dist", action="store_true", help="組ごとの枚数の分布も出す")
    args = p.parse_args()

    groups = dict(args.group)
    conds = [(c, parse_cond(c, set(groups))) for c in args.cond]
    for seen in args.seen:
        table = outcomes(args.deck, seen, groups)
        print(f"== {args.deck}枚から{seen}枚")
        for text, check in conds:
            prob = sum(pr for hand, pr in table if check(hand))
            print(f"{text}: {prob:.1%}")
        if args.dist:
            for name in groups:
                dist: dict[int, float] = {}
                for hand, pr in table:
                    dist[hand[name]] = dist.get(hand[name], 0.0) + pr
                print(f"{name}: " + "  ".join(f"{k}枚 {v:.1%}" for k, v in sorted(dist.items())))


if __name__ == "__main__":
    main()
