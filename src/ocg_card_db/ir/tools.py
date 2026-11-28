"""Tools for an LLM agent searching synergies (docs/strategy/synergy-agent.md M1).

- ``materials_for``: Extra Deck monsters that can use the given cards as materials, and
  whether the given cards alone can summon them (or overlay them on one of the cards).
- ``text_search``: card names and texts matching a regular expression (all cards, also those
  without an IR).
- ``references``: cards naming this card or its archetypes, and the names this card refers to.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ocg_card_db.ir.filters import EXTRA_DECK_TYPES, card_matches
from ocg_card_db.ir.model import Restriction
from ocg_card_db.ir.query import IRIndex, QueryError
from ocg_card_db.ir.rank import Ranker, active_restrictions, card_ids
from ocg_card_db.ir.repository import CardRecord, IRRepository

_NAME_OPS = re.compile(r'"op":"(?:archetype|name|name_mentions)","name":"((?:[^"\\]|\\.)*)"')


# ---------------------------------------------------------------- materials


@dataclass(frozen=True, slots=True)
class MaterialUse:
    cid: int
    name: str
    method: str
    usable: tuple[str, ...]  # the given cards that meet a slot filter
    summonable: bool | None  # the given cards alone can summon it
    overlay_on: tuple[str, ...] = ()  # given cards it can be overlaid on (「〜の上に重ねて」)
    overlay_unknown: tuple[str, ...] = ()  # the overlay condition cannot be judged for these
    linked: str | None = None  # why it belongs with the given cards (theme, name)
    restricted: bool = False  # an active restriction forbids special summoning it
    why: tuple[str, ...] = field(default=())


def materials_for(
    index: IRIndex,
    cards: Sequence[int],
    *,
    copies: int = 1,
    restrictions: Iterable[Restriction] = (),
    context: Sequence[int] = (),
    ranker: Ranker | None = None,
) -> list[MaterialUse]:
    """Extra Deck monsters for which some of ``cards`` can be materials.

    ``copies``: how many copies of each given card are available (1 for a board, 3 for a deck).
    ``context``: deck cards; a monster linked to them (theme, name) is listed first.
    Sorted: summonable by the given cards first, then by how many given cards are usable.
    """
    ranker = ranker or Ranker(index)
    active = list(restrictions)
    given = [index.facts[c] for c in cards]
    out: list[MaterialUse] = []
    for cid, ir in index.irs.items():
        facts = index.facts[cid]
        if not (facts.monster_types() & EXTRA_DECK_TYPES):
            continue
        spec = ir.summon.materials
        usable: list[str] = []
        if spec is not None:
            for g in given:
                if g.card.cid == cid or g.card.card_type != "monster":
                    continue
                if not spec.slots or any(
                    card_matches(s.filter, g) is not False for s in spec.slots
                ):
                    usable.append(g.card.name)
        overlay: list[str] = []
        overlay_unknown: list[str] = []
        for p in ir.summon.alt_procedures:
            if p.method != "xyz_overlay" or p.overlay_on is None:
                continue
            for g in given:
                if g.card.cid == cid:
                    continue
                result = card_matches(p.overlay_on, g)
                if result is True:
                    overlay.append(g.card.name)
                elif result is None:
                    overlay_unknown.append(g.card.name)
        if not usable and not overlay and not overlay_unknown:
            continue
        linked = next((w for g in [*cards, *context] if (w := ranker.link(cid, g))), None)
        summonable = ranker.summonable(cid, list(cards), copies=copies) if usable else None
        restricted = any(ranker.violates(r, cid) is True for r in active)
        why = []
        if spec is not None and spec.extra_sources:
            why.append("素材の取得元の追加あり (手札・相手フィールドなど)")
        out.append(
            MaterialUse(
                cid,
                facts.card.name,
                spec.method if spec else "xyz_overlay",
                tuple(dict.fromkeys(usable)),
                summonable,
                tuple(dict.fromkeys(overlay)),
                tuple(dict.fromkeys(overlay_unknown)),
                linked,
                restricted,
                tuple(why),
            )
        )
    out.sort(
        key=lambda m: (
            m.restricted,
            not (m.summonable or m.overlay_on),
            m.linked is None,
            -len(m.usable),
            m.name,
        )
    )
    return out


# ---------------------------------------------------------------- text search


@dataclass(frozen=True, slots=True)
class TextHit:
    cid: int
    name: str
    lines: tuple[str, ...]
    has_ir: bool


def text_search(
    cards: Iterable[CardRecord], pattern: str, *, with_ir: set[int] | None = None
) -> list[TextHit]:
    """Cards whose name or text matches ``pattern`` (a regular expression)."""
    rx = re.compile(pattern)
    hits = []
    for c in cards:
        body = "\n".join(x for x in (c.name, c.text, c.pendulum_text) if x)
        if not rx.search(body):
            continue
        lines = tuple(line for line in body.splitlines() if rx.search(line))
        hits.append(TextHit(c.cid, c.name, lines, with_ir is None or c.cid in with_ir))
    hits.sort(key=lambda h: -h.cid)  # newest first
    return hits


# ---------------------------------------------------------------- references


@dataclass(frozen=True, slots=True)
class References:
    name: str
    themes: tuple[str, ...]
    refers_to: tuple[str, ...]  # names and archetypes this card's effects name
    referred_by: tuple[tuple[str, str], ...]  # (card, which of this card's names it uses)


def references(index: IRIndex, cid: int) -> References:
    ranker = Ranker(index)
    mine = ranker.themes[cid] | index.facts[cid].names
    referred: list[tuple[str, str]] = []
    for other, ir in index.irs.items():
        if other == cid:
            continue
        names = set(_NAME_OPS.findall(ir.model_dump_json()))
        names.update(a.name for a in ir.archetypes if a.relation == "text_reference")
        hit = sorted(names & mine)
        if hit:
            referred.append((index.name(other), hit[0]))
    referred.sort(key=lambda r: r[0])
    return References(
        index.name(cid),
        tuple(sorted(ranker.themes[cid])),
        tuple(sorted(ranker.refs[cid])),
        tuple(referred),
    )


# ---------------------------------------------------------------- decks


def deck_names(path: Path | None) -> list[str]:
    """Card names of a deck recipe (none without a path)."""
    if path is None:
        return []
    from ocg_card_db.decks import load_deck

    return list(dict.fromkeys(c.name for c in load_deck(path).all_cards()))


def run_deck(args: argparse.Namespace, repo: IRRepository) -> int:
    from ocg_card_db.decks import DeckParseError, load_deck

    try:
        deck = load_deck(args.path)
    except (OSError, DeckParseError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    stored = repo.stored([c.cid for c in deck.all_cards()])
    print(f"## {deck.name}")
    for title, cards in (("メイン", deck.main), ("EX", deck.extra), ("サイド", deck.side)):
        if not cards:
            continue
        print(f"{title} ({sum(c.count for c in cards)} 枚)")
        for c in cards:
            row = stored.get(c.cid)
            state = "IR なし" if row is None or row.ir is None else row.status
            print(f"- {c.name} ×{c.count} [{state}]")
    return 0


# ---------------------------------------------------------------- commands


def _ids(index: IRIndex, names: Sequence[str]) -> list[int] | None:
    try:
        return card_ids(index, names)
    except QueryError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return None


def run_materials(args: argparse.Namespace, repo: IRRepository) -> int:
    index = IRIndex.load(repo)
    cards = _ids(index, args.card)
    if cards is None:
        return 2
    try:
        restrictions = active_restrictions(index, args.restrict)
    except QueryError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    context = _ids(index, [*args.context, *deck_names(getattr(args, "deck", None))])
    if context is None:
        return 2
    uses = materials_for(
        index, cards, copies=args.copies, restrictions=restrictions, context=context
    )
    if not args.all:
        uses = [u for u in uses if u.summonable or u.overlay_on or u.overlay_unknown]
    uses = uses[: args.limit]
    if args.json:
        print(json.dumps([_use_json(u) for u in uses], ensure_ascii=False, indent=2))
        return 0
    label = "指定したカードで召喚・重ねて出せる" if not args.all else "素材にできる"
    print(f"{len(uses)} 件 ({label}EXモンスター。各カード {args.copies} 枚として計算)")
    for u in uses:
        facts = index.facts[u.cid]
        card = facts.card
        if card.level:
            stats = f"レベル{card.level}"
        elif card.rank:
            stats = f"ランク{card.rank}"
        else:
            stats = f"リンク{card.link}"
        flags = []
        if u.summonable:
            flags.append("召喚できる")
        if u.overlay_on:
            flags.append(f"{'・'.join(u.overlay_on)} に重ねて出せる")
        if u.overlay_unknown:
            flags.append(f"{'・'.join(u.overlay_unknown)} に重ねられるかは判定不能")
        if u.linked:
            flags.append(u.linked)
        if u.restricted:
            flags.append("制約で特殊召喚できない")
        print(f"- {u.name} ({card.attribute} / {u.method} / {stats}) {'、'.join(flags)}")
        if u.usable:
            print(f"    素材にできる: {'、'.join(u.usable)}")
        for w in u.why:
            print(f"    {w}")
    return 0


def _use_json(u: MaterialUse) -> dict[str, object]:
    return {
        "card": u.name,
        "method": u.method,
        "usable": list(u.usable),
        "summonable": u.summonable,
        "overlay_on": list(u.overlay_on),
        "overlay_unknown": list(u.overlay_unknown),
        "linked": u.linked,
        "restricted": u.restricted,
        "notes": list(u.why),
    }


def run_text(args: argparse.Namespace, repo: IRRepository) -> int:
    try:
        re.compile(args.pattern)
    except re.error as exc:
        print(f"エラー: 正規表現が正しくありません: {exc}", file=sys.stderr)
        return 2
    cards = repo.load_cards()
    with_ir = set(repo.stored([c.cid for c in cards]))
    hits = text_search(cards, args.pattern, with_ir=with_ir)
    print(f"{len(hits)} 件 (新しい順に {min(len(hits), args.limit)} 件を表示)")
    for h in hits[: args.limit]:
        mark = "" if h.has_ir else " [IR なし]"
        print(f"- {h.name}{mark}")
        for line in h.lines[:3]:
            print(f"    {line[:160]}")
    return 0


def run_refs(args: argparse.Namespace, repo: IRRepository) -> int:
    index = IRIndex.load(repo)
    ids = _ids(index, [args.card])
    if ids is None:
        return 2
    r = references(index, ids[0])
    print(f"## {r.name}")
    print(f"テーマ: {'、'.join(r.themes) or 'なし'}")
    print(f"このカードが指定する名前・テーマ: {'、'.join(r.refers_to) or 'なし'}")
    print(f"このカード・テーマを指定するカード ({len(r.referred_by)} 枚):")
    for name, via in r.referred_by[: args.limit]:
        print(f"- {name} (「{via}」)")
    return 0
