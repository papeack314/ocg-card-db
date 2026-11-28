"""Ranking of match hits by how likely they are a useful synergy (no model calls).

Matching (query.IRIndex) answers "can these two parts connect?". Most generic parts connect to
a large share of all cards (「墓地のモンスター」, 「装備カード」), so the hits need an order.
The order uses signals the IR already holds:

- ``link``: the two cards are in the same archetype, or one names the other or its archetype
  (filters 「X」 / text references). Theme packages are built from these links.
- ``context``: the hit card is linked to a card of the given context (a deck or engine).
- ``specific``: the hit part is about few cards (the card itself, or a narrow filter). A part
  that accepts 「モンスター」 is weaker evidence than one that accepts 「Sモンスター」.
- ``recovery``: the hit uses the card as a resource (summons it, adds it to the hand, equips
  it, triggers on it) rather than only removing it.
- ``strength``: the match is certain (always) rather than possible or undetermined.
- ``summonable``: the hit card is an Extra Deck monster the context cards can summon by
  themselves (levels, ranks and link ratings add up; slot filters and the tuner are met).
- ``ease``: the hit effect has few conditions, costs and restrictions.
- ``restricted``: an active restriction of the context (「このターン、自分は風・地属性モンスター
  しか特殊召喚できない」) forbids special summoning the hit card. It lowers the hit, so that a
  card the deck cannot use under its own lock does not rank high; it is not removed.

Each signal is reported so that the order can be explained.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from pydantic import BaseModel

from ocg_card_db.ir.filters import CardFacts, card_matches
from ocg_card_db.ir.model import (
    Action,
    FArchetype,
    Filter,
    FName,
    FNameMentions,
    Restriction,
    Subject,
    effect_events,
    iter_effects,
)
from ocg_card_db.ir.query import IRIndex, MatchHit, PartRef, QueryError
from ocg_card_db.ir.vocab import Verb, Zone

WEIGHTS: dict[str, float] = {
    "link": 3.0,
    "context": 2.0,
    "specific": 2.0,
    "recovery": 1.0,
    "strength": 0.5,
    "summonable": 1.0,
    "ease": 0.5,
    "restricted": 4.0,
}

# Verbs that use the moved card as a resource when they take it from the GY / banishment.
_RECOVERY_VERBS = frozenset(
    {
        Verb.SPECIAL_SUMMON,
        Verb.ADD_TO_HAND,
        Verb.RETURN_TO_HAND,
        Verb.EQUIP,
        Verb.ATTACH_MATERIAL,
        Verb.SET,
    }
)
SAMPLE = 500  # cards used to estimate the share of cards a filter accepts
COPIES = 3  # copies of each context card a deck may hold
_STRENGTH_SCORE = {"always": 1.0, "possible": 0.5, "unknown": 0.0}


@dataclass(frozen=True, slots=True)
class RankedHit:
    hit: MatchHit
    score: float
    signals: tuple[tuple[str, float, str], ...]  # (signal, value, why)


_ARCHETYPE_OP = re.compile(r'"op":"archetype","name":"((?:[^"\\]|\\.)*)"')


class _Lazy(dict[int, frozenset[str]]):
    """A dict that computes a missing value with ``fn`` and keeps it."""

    def __init__(self, fn: Callable[[int], frozenset[str]]) -> None:
        super().__init__()
        self._fn = fn

    def __missing__(self, key: int) -> frozenset[str]:
        value = self._fn(key)
        self[key] = value
        return value


def _walk(node: Any) -> Iterator[Any]:
    if isinstance(node, BaseModel):
        yield node
        for name in type(node).model_fields:
            yield from _walk(getattr(node, name))
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


@dataclass
class Ranker:
    index: IRIndex
    _specificity: dict[str, float] = field(default_factory=dict)
    _summonable: dict[tuple[int, frozenset[int], int], bool | None] = field(default_factory=dict)

    # ------------------------------------------------------------ card links

    @cached_property
    def _archetype_names(self) -> frozenset[str]:
        """Archetype names used anywhere in the IRs (from the JSON, which is fast to scan)."""
        names: set[str] = set()
        for ir in self.index.irs.values():
            names.update(a.name for a in ir.archetypes)
            names.update(_ARCHETYPE_OP.findall(ir.model_dump_json()))
        return frozenset(names)

    @cached_property
    def themes(self) -> dict[int, frozenset[str]]:
        """Archetypes each card belongs to (by name, ruby or the IR); computed per card on use."""

        def of(cid: int) -> frozenset[str]:
            facts = self.index.facts[cid]
            # A one-letter name (「N」) would match many card names as a substring; such names
            # count only when the IR lists the card as a member.
            return frozenset(
                a
                for a in self._archetype_names
                if (len(a) > 1 and facts.in_archetype(a)) or a in facts.archetypes
            )

        return _Lazy(of)

    @cached_property
    def refs(self) -> dict[int, frozenset[str]]:
        """Archetype and card names each card refers to in its effects; computed on use."""

        def of(cid: int) -> frozenset[str]:
            ir = self.index.irs[cid]
            names = {n.name for n in _walk(ir) if isinstance(n, (FArchetype, FName, FNameMentions))}
            names.update(a.name for a in ir.archetypes if a.relation == "text_reference")
            return frozenset(names - {self.index.name(cid)})

        return _Lazy(of)

    def _names_of(self, cid: int) -> frozenset[str]:
        return self.themes[cid] | self.index.facts[cid].names

    def link(self, a: int, b: int) -> str | None:
        """Why cards ``a`` and ``b`` belong together, or None."""
        if a == b:
            return None
        shared = self.themes[a] & self.themes[b]
        if shared:
            return f"同じテーマ「{sorted(shared)[0]}」"
        for x, y in ((a, b), (b, a)):
            named = self.refs[x] & self._names_of(y)
            if named:
                return f"{self.index.name(x)} が「{sorted(named)[0]}」を指定"
        return None

    # ------------------------------------------------------------ parts

    @cached_property
    def _sample(self) -> list[CardFacts]:
        """At most SAMPLE cards, evenly spread, to estimate how many cards a filter accepts."""
        facts = [self.index.facts[c] for c in sorted(self.index.facts)]
        step = max(1, len(facts) // SAMPLE)
        return facts[::step]

    def specificity(self, f: Filter | None) -> float:
        """1 - share of the cards the filter accepts (0 for no filter; estimated on a sample)."""
        if f is None:
            return 0.0
        key = repr(f)
        if key not in self._specificity:
            sample = self._sample
            accepted = sum(1 for x in sample if card_matches(f, x) is not False)
            self._specificity[key] = 1.0 - accepted / max(len(sample), 1)
        return self._specificity[key]

    def _subject_specificity(self, subject: Subject | None) -> float:
        if subject is None:
            return 0.0
        if subject.ref == "self":
            return 1.0
        return self.specificity(subject.filter)

    def _part(self, hit: MatchHit) -> tuple[list[Subject], Action | None]:
        """The subjects the hit part is about, and its action (for action / cost parts)."""
        ref = PartRef(hit.cid, hit.effect_label, hit.part)
        if hit.part.startswith(("action:", "cost:")):
            _, action = self.index.action(ref)
            return [action.object], action
        effect = self.index.effect(ref)
        if hit.part == "event":
            return [ev.subject for ev in effect_events(effect)], None
        return [c.subject for c in effect.conditions if c.subject is not None], None

    # ------------------------------------------------------------ summoning

    def summonable(
        self, target: int, materials: Sequence[int], *, copies: int = COPIES
    ) -> bool | None:
        """Can ``materials`` summon ``target`` by its material spec?

        Each material card counts as ``copies`` copies (a deck may hold 3; a board has 1).
        Only Synchro, Xyz and Link are checked (None for other methods or without a spec).
        A material must meet one of the slot filters. Of the group constraints, 「〜を含む」
        (contains a card matching the filter) and 「カード名が異なる」 are checked; the rest
        are not, so True means "the materials and the levels / ratings can add up".
        """
        key = (target, frozenset(materials), copies)
        if key not in self._summonable:
            self._summonable[key] = self._summonable_uncached(target, key[1], copies)
        return self._summonable[key]

    def _summonable_uncached(
        self, target: int, materials: frozenset[int], copies: int
    ) -> bool | None:
        spec = self.index.irs[target].summon.materials
        if spec is None or spec.method not in ("synchro", "xyz", "link"):
            return None
        goal = self.index.facts[target].card
        distinct = [
            f
            for c in materials
            if c != target
            and (f := self.index.facts[c]).card.card_type == "monster"
            and (not spec.slots or any(card_matches(s.filter, f) is not False for s in spec.slots))
        ]
        for g in spec.group:
            if g.kind == "contains" and not any(
                card_matches(g.filter, f) is not False for f in distinct
            ):
                return False
        names_differ = any(g.kind == "all_different" and g.property == "name" for g in spec.group)
        pool = [f for f in distinct for _ in range(1 if names_differ else copies)]
        hi = spec.max or 99
        if spec.method == "xyz":
            same = [f for f in pool if f.card.level == goal.rank]
            return len(same) >= (spec.min or 2)
        if spec.method == "synchro":
            if goal.level is None:
                return None
            tuners = [f for f in pool if "tuner" in f.monster_types() and f.card.level]
            others = [
                f.card.level for f in pool if "tuner" not in f.monster_types() and f.card.level
            ]
            return any(
                _reachable(others, goal.level - t.card.level, 1, hi - 1)  # type: ignore[operator]
                for t in tuners
            )
        if goal.link is None:
            return None
        ratings = [(f.card.link or 1) if "link" in f.monster_types() else 1 for f in pool]
        return _reachable(ratings, goal.link, spec.min or 1, hi)

    # ------------------------------------------------------------ ranking

    def rank(
        self,
        hits: Iterable[MatchHit],
        *,
        context: Iterable[int] = (),
        restrictions: Iterable[Restriction] = (),
    ) -> list[RankedHit]:
        context_ids = list(context)
        active = list(restrictions)
        ranked = [self._score(hit, context_ids, active) for hit in hits]
        ranked.sort(key=lambda r: (-r.score, r.hit.card_name, r.hit.effect_label))
        return ranked

    def violates(self, r: Restriction, cid: int) -> bool | None:
        """Does special summoning card ``cid`` break restriction ``r``? None: cannot tell."""
        facts = self.index.facts[cid]
        if r.action != "special_summon" or r.who == "opponent":
            return False
        if facts.card.card_type != "monster":
            return False
        extra = facts.can_be_in(Zone.EXTRA_DECK) and not facts.can_be_in(Zone.DECK)
        if r.from_zones:
            places = set(r.from_zones)
            if (Zone.EXTRA_DECK not in places) if extra else (places <= {Zone.EXTRA_DECK}):
                return False  # the restriction is about summons from elsewhere
        matched = card_matches(r.filter, facts)
        if r.kind == "only":
            return None if matched is None else not matched
        if r.kind == "cannot":
            return matched
        return False

    def _score(
        self, hit: MatchHit, context: list[int], restrictions: Sequence[Restriction] = ()
    ) -> RankedHit:
        signals: list[tuple[str, float, str]] = []
        for r in restrictions:
            broken = self.violates(r, hit.cid)
            if broken is not False:
                note = "文脈の制約で特殊召喚できない" + ("" if broken else " (判定不能)")
                signals.append(("restricted", -1.0 if broken else -0.5, note))
                break
        try:
            subjects, action = self._part(hit)
        except QueryError:
            subjects, action = [], None
        for cid in context:
            why = self.link(hit.cid, cid)
            if why:
                signals.append(("context", 1.0, why))
                break
        spec = max((self._subject_specificity(s) for s in subjects), default=0.0)
        if spec:
            signals.append(("specific", spec, f"対象の狭さ {spec:.2f}"))
        if action is None or (
            action.verb in _RECOVERY_VERBS
            and any(z in (Zone.GY, Zone.BANISHED) for z in action.from_zones)
        ):
            signals.append(("recovery", 1.0, "誘発・条件" if action is None else str(action.verb)))
        signals.append(("strength", _STRENGTH_SCORE[hit.strength], hit.strength))
        if context and self.summonable(hit.cid, context):
            signals.append(("summonable", 1.0, "文脈のカードだけで召喚できる"))
        try:
            effect = self.index.effect(PartRef(hit.cid, hit.effect_label, hit.part))
            burden = len(effect.conditions) + len(effect.costs) + len(effect.restrictions)
            signals.append(("ease", 1.0 / (1 + burden), f"条件・コスト・制約 {burden}"))
        except QueryError:
            pass
        score = sum(WEIGHTS[name] * value for name, value, _ in signals)
        return RankedHit(hit, score, tuple(signals))

    def rank_match(
        self,
        ref: PartRef,
        hits: Iterable[MatchHit],
        *,
        context: Iterable[int] = (),
        restrictions: Iterable[Restriction] = (),
    ) -> list[RankedHit]:
        """Rank hits of a match from ``ref``: links to the ``ref`` card count as ``link``."""
        ranked = []
        for r in self.rank(hits, context=context, restrictions=restrictions):
            why = self.link(r.hit.cid, ref.cid)
            if why:
                signals = (("link", 1.0, why), *r.signals)
                r = RankedHit(r.hit, r.score + WEIGHTS["link"], signals)
            ranked.append(r)
        ranked.sort(key=lambda r: (-r.score, r.hit.card_name, r.hit.effect_label))
        return ranked


def active_restrictions(index: IRIndex, refs: Iterable[str]) -> list[Restriction]:
    """Restrictions of the effects named ``カード名:効果番号`` (the effects the context used)."""
    out: list[Restriction] = []
    for ref in refs:
        name, sep, label = ref.rpartition(":")
        if not sep:
            raise QueryError(f"制約の指定は「カード名:効果番号」です: {ref}")
        cid = card_ids(index, [name])[0]
        found = [e for e in iter_effects(index.irs[cid].effects) if e.label == label]
        if not found:
            raise QueryError(f"効果 {label} がありません: {name}")
        for effect in found:
            out += effect.restrictions
            out += [r for choice in effect.choices for r in choice.restrictions]
    return out


def card_ids(index: IRIndex, names: Iterable[str]) -> list[int]:
    by_name = {c.name: cid for cid, c in index.cards.items()}
    missing = [n for n in names if n not in by_name]
    if missing:
        raise QueryError(f"効果表現がありません: {', '.join(missing)}")
    return [by_name[n] for n in names]


def _reachable(values: Sequence[int], total: int, lo: int, hi: int) -> bool:
    """Is there a sub-multiset of ``values`` with ``lo``..``hi`` members summing to ``total``?"""
    if total <= 0:
        return False
    # reach[k] = sums reachable with exactly k members
    reach: list[set[int]] = [{0}]
    for v in values:
        for k in range(min(len(reach), hi), 0, -1):
            new = {x + v for x in reach[k - 1] if x + v <= total}
            if k == len(reach):
                reach.append(new)
            else:
                reach[k] |= new
    return any(total in reach[k] for k in range(lo, min(hi, len(reach) - 1) + 1))
