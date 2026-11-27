"""Normalization, containment and overlap of Filter trees (research R8).

A filter is normalized to a disjunction of conjunctions (``Conj``). Each conjunction keeps,
per property, the set of allowed values (``None`` = unconstrained). On top of that:

- ``relation(a, b)`` says whether every card matching ``a`` matches ``b`` (``always``), some
  may (``possible``), none can (``never``), or the vocabulary cannot tell (``unknown``).
- ``card_matches(f, card)`` evaluates a filter against a concrete card.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, get_args

from ocg_card_db.ir.model import (
    AttributeName,
    FAnd,
    FArchetype,
    FAttribute,
    FCardType,
    Filter,
    FMonsterType,
    FName,
    FNameMentions,
    FNot,
    FOr,
    FRace,
    FSameAs,
    FSpellTrapType,
    FStat,
    FState,
    FUnknown,
    MonsterTypeName,
    RaceName,
    SpellTrapTypeName,
)
from ocg_card_db.ir.repository import CardRecord
from ocg_card_db.ir.vocab import Zone

Relation = Literal["always", "possible", "never", "unknown"]

CARD_TYPES: frozenset[str] = frozenset({"monster", "spell", "trap"})
ATTRIBUTES: frozenset[str] = frozenset(get_args(AttributeName))
RACES: frozenset[str] = frozenset(get_args(RaceName))
SPELL_TRAP_TYPES: frozenset[str] = frozenset(get_args(SpellTrapTypeName))
MONSTER_TYPES: frozenset[str] = frozenset(get_args(MonsterTypeName))
STATS = ("level", "rank", "link", "atk", "def", "pendulum_scale")

EXTRA_DECK_TYPES: frozenset[str] = frozenset({"fusion", "synchro", "xyz", "link"})

MONSTER_TYPE_JA: dict[str, str] = {
    "通常": "normal",
    "効果": "effect",
    "融合": "fusion",
    "儀式": "ritual",
    "シンクロ": "synchro",
    "エクシーズ": "xyz",
    "リンク": "link",
    "ペンデュラム": "pendulum",
    "チューナー": "tuner",
    "トゥーン": "toon",
    "スピリット": "spirit",
    "ユニオン": "union",
    "デュアル": "gemini",
    "リバース": "flip",
}
SPELL_TRAP_TYPE_JA: dict[str, str] = {
    "通常": "normal",
    "速攻": "quick_play",
    "永続": "continuous",
    "装備": "equip",
    "フィールド": "field",
    "儀式": "ritual",
    "カウンター": "counter",
}
_INF = 10**9


@dataclass(frozen=True)
class Conj:
    card_type: frozenset[str] | None = None
    attribute: frozenset[str] | None = None
    race: frozenset[str] | None = None
    spell_trap_type: frozenset[str] | None = None
    mt_any: tuple[frozenset[str], ...] = ()
    """Each group: the card has at least one of these monster types."""
    mt_none: frozenset[str] = frozenset()
    stats: tuple[tuple[str, int, int], ...] = ()
    names: frozenset[str] | None = None
    names_not: frozenset[str] = frozenset()
    archetypes: frozenset[str] = frozenset()
    archetypes_not: frozenset[str] = frozenset()
    mentions: frozenset[str] = frozenset()
    states: frozenset[str] = frozenset()
    states_not: frozenset[str] = frozenset()
    unknown: bool = False

    def stat_range(self, stat: str) -> tuple[int, int]:
        lo, hi = -_INF, _INF
        for name, a, b in self.stats:
            if name == stat:
                lo, hi = max(lo, a), min(hi, b)
        return lo, hi


TOP = Conj()


def _meet_sets(a: frozenset[str] | None, b: frozenset[str] | None) -> frozenset[str] | None:
    if a is None:
        return b
    if b is None:
        return a
    return a & b


def meet(a: Conj, b: Conj) -> Conj:
    return Conj(
        card_type=_meet_sets(a.card_type, b.card_type),
        attribute=_meet_sets(a.attribute, b.attribute),
        race=_meet_sets(a.race, b.race),
        spell_trap_type=_meet_sets(a.spell_trap_type, b.spell_trap_type),
        mt_any=a.mt_any + b.mt_any,
        mt_none=a.mt_none | b.mt_none,
        stats=a.stats + b.stats,
        names=_meet_sets(a.names, b.names),
        names_not=a.names_not | b.names_not,
        archetypes=a.archetypes | b.archetypes,
        archetypes_not=a.archetypes_not | b.archetypes_not,
        mentions=a.mentions | b.mentions,
        states=a.states | b.states,
        states_not=a.states_not | b.states_not,
        unknown=a.unknown or b.unknown,
    )


def _monster(c: Conj) -> Conj:
    return meet(c, Conj(card_type=frozenset({"monster"})))


def normalize(f: Filter | None) -> list[Conj]:
    """Disjunctive normal form. ``None`` means "any card"."""
    if f is None:
        return [TOP]
    return _dnf(f, negate=False)


def _product(parts: Iterable[list[Conj]]) -> list[Conj]:
    result = [TOP]
    for part in parts:
        result = [meet(a, b) for a in result for b in part]
    return result


def _dnf(f: Filter, *, negate: bool) -> list[Conj]:
    if isinstance(f, FAnd):
        parts = [_dnf(arg, negate=negate) for arg in f.args]
        return [c for p in parts for c in p] if negate else _product(parts)
    if isinstance(f, FOr):
        parts = [_dnf(arg, negate=negate) for arg in f.args]
        return _product(parts) if negate else [c for p in parts for c in p]
    if isinstance(f, FNot):
        return _dnf(f.arg, negate=not negate)
    if isinstance(f, (FUnknown, FSameAs)):
        return [Conj(unknown=True)]
    return _atom(f, negate)


def _allowed(values: Iterable[str], universe: frozenset[str], negate: bool) -> frozenset[str]:
    chosen = frozenset(values)
    return universe - chosen if negate else chosen


def _atom(f: Filter, negate: bool) -> list[Conj]:
    if isinstance(f, FCardType):
        return [Conj(card_type=_allowed(f.values, CARD_TYPES, negate))]
    if isinstance(f, FAttribute):
        if negate:  # non-monsters have no attribute, so they satisfy the negation
            return [
                Conj(card_type=frozenset({"spell", "trap"})),
                Conj(card_type=frozenset({"monster"}), attribute=ATTRIBUTES - frozenset(f.values)),
            ]
        return [_monster(Conj(attribute=frozenset(f.values)))]
    if isinstance(f, FRace):
        if negate:
            return [
                Conj(card_type=frozenset({"spell", "trap"})),
                Conj(card_type=frozenset({"monster"}), race=RACES - frozenset(f.values)),
            ]
        return [_monster(Conj(race=frozenset(f.values)))]
    if isinstance(f, FSpellTrapType):
        allowed = _allowed(f.values, SPELL_TRAP_TYPES, negate)
        return [Conj(card_type=frozenset({"spell", "trap"}), spell_trap_type=allowed)]
    if isinstance(f, FMonsterType):
        if negate:
            return [Conj(mt_none=frozenset(f.values))]
        return [_monster(Conj(mt_any=(frozenset(f.values),)))]
    if isinstance(f, FStat):
        lo = f.min if f.min is not None else -_INF
        hi = f.max if f.max is not None else _INF
        if not negate:
            return [_monster(Conj(stats=((f.op, lo, hi),)))]
        out = []
        if f.min is not None:
            out.append(Conj(stats=((f.op, -_INF, f.min - 1),)))
        if f.max is not None:
            out.append(Conj(stats=((f.op, f.max + 1, _INF),)))
        return out or [Conj(stats=((f.op, 1, 0),))]
    if isinstance(f, FName):
        return (
            [Conj(names_not=frozenset({f.name}))] if negate else [Conj(names=frozenset({f.name}))]
        )
    if isinstance(f, FArchetype):
        return (
            [Conj(archetypes_not=frozenset({f.name}))]
            if negate
            else [Conj(archetypes=frozenset({f.name}))]
        )
    if isinstance(f, FNameMentions):
        return [Conj(unknown=True)] if negate else [Conj(mentions=frozenset({f.name}))]
    if isinstance(f, FState):
        return (
            [Conj(states_not=frozenset({f.value}))]
            if negate
            else [Conj(states=frozenset({f.value}))]
        )
    return [Conj(unknown=True)]


# ---------------------------------------------------------------- relations


def satisfiable(c: Conj) -> bool:
    for allowed in (c.card_type, c.attribute, c.race, c.spell_trap_type, c.names):
        if allowed is not None and not allowed:
            return False
    for group in c.mt_any:
        if not group - c.mt_none:
            return False
    for stat in {s for s, _, _ in c.stats}:
        lo, hi = c.stat_range(stat)
        if lo > hi:
            return False
    if c.names is not None and c.names <= c.names_not:
        return False
    return not (c.archetypes & c.archetypes_not or c.states & c.states_not)


def _set_within(inner: frozenset[str] | None, outer: frozenset[str] | None) -> bool:
    if outer is None:
        return True
    return inner is not None and inner <= outer


def conj_within(a: Conj, b: Conj) -> bool:
    """True if every card matching ``a`` matches ``b`` (sound, not complete)."""
    if not _set_within(a.card_type, b.card_type):
        return False
    for name in ("attribute", "race", "spell_trap_type", "names"):
        if not _set_within(getattr(a, name), getattr(b, name)):
            return False
    for group in b.mt_any:
        if not any(g <= group for g in a.mt_any):
            return False
    if not b.mt_none <= a.mt_none:
        return False
    for stat, _, _ in b.stats:
        a_lo, a_hi = a.stat_range(stat)
        b_lo, b_hi = b.stat_range(stat)
        if not (b_lo <= a_lo and a_hi <= b_hi):
            return False
    if not b.names_not <= a.names_not and a.names is None:
        return False
    if a.names is not None and a.names & b.names_not:
        return False
    return (
        b.archetypes <= a.archetypes
        and b.archetypes_not <= a.archetypes_not
        and b.mentions <= a.mentions
        and b.states <= a.states
        and b.states_not <= a.states_not
    )


# Filters of loaded IRs live as long as the index, so results are cached by object identity
# (the filter itself is kept in the cache, so its id cannot be reused).
_DNF_CACHE: dict[int, tuple[object, list[Conj]]] = {}
_RELATION_CACHE: dict[tuple[int, int], tuple[object, object, Relation]] = {}


def _satisfiable_dnf(f: Filter | None) -> list[Conj]:
    if f is None:
        return [TOP]
    hit = _DNF_CACHE.get(id(f))
    if hit is not None and hit[0] is f:
        return hit[1]
    conjs = [c for c in normalize(f) if satisfiable(c)]
    _DNF_CACHE[id(f)] = (f, conjs)
    return conjs


def relation(a: Filter | None, b: Filter | None) -> Relation:
    """How the cards described by ``a`` relate to those described by ``b``."""
    key = (id(a), id(b))
    hit = _RELATION_CACHE.get(key)
    if hit is not None and hit[0] is a and hit[1] is b:
        return hit[2]
    result = _relation(a, b)
    _RELATION_CACHE[key] = (a, b, result)
    return result


def _relation(a: Filter | None, b: Filter | None) -> Relation:
    da = _satisfiable_dnf(a)
    db = _satisfiable_dnf(b)
    if not da or not db:
        return "never"
    if any(c.unknown for c in da + db):
        if any(satisfiable(meet(x, y)) for x in da for y in db):
            return "unknown"
        return "never"
    if all(any(conj_within(x, y) for y in db) for x in da):
        return "always"
    if any(satisfiable(meet(x, y)) for x in da for y in db):
        return "possible"
    return "never"


# ---------------------------------------------------------------- concrete cards


@dataclass(frozen=True)
class CardFacts:
    """A card with the facts filters need, including IR-derived names and archetypes."""

    card: CardRecord
    names: frozenset[str] = field(default_factory=frozenset)
    archetypes: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def of(
        cls, card: CardRecord, aliases: Iterable[str] = (), archetypes: Iterable[str] = ()
    ) -> CardFacts:
        return cls(card, frozenset({card.name, *aliases}), frozenset(archetypes))

    def monster_types(self) -> frozenset[str]:
        return frozenset(
            MONSTER_TYPE_JA[t] for t in self.card.monster_types if t in MONSTER_TYPE_JA
        )

    def stat(self, name: str) -> int | None:
        c = self.card
        return {
            "level": c.level,
            "rank": c.rank,
            "link": c.link,
            "atk": c.atk,
            "def": c.def_,
            "pendulum_scale": None,
        }[name]

    def can_be_in(self, zone: Zone) -> bool:
        """False when the card can never be in ``zone`` (a Synchro monster in the hand or Deck)."""
        types = self.monster_types()
        extra = bool(types & EXTRA_DECK_TYPES)
        if zone in (Zone.HAND, Zone.DECK):
            return not extra
        if zone == Zone.EXTRA_DECK:
            return extra or "pendulum" in types
        if zone == Zone.PENDULUM_ZONE:
            return "pendulum" in types
        return True

    def mentions(self, name: str) -> bool:
        """「X」のカード名が記された: the card text quotes the name."""
        quoted = f"「{name}」"
        return quoted in self.card.text or quoted in (self.card.pendulum_text or "")

    def in_archetype(self, name: str) -> bool:
        if name in self.archetypes or any(name in n for n in self.names):
            return True
        return bool(self.card.ruby) and name in (self.card.ruby or "")


def _conj_matches(c: Conj, facts: CardFacts) -> bool | None:
    card = facts.card
    if c.card_type is not None and card.card_type not in c.card_type:
        return False
    if c.attribute is not None and card.attribute not in c.attribute:
        return False
    if c.race is not None and card.race not in c.race:
        return False
    if c.spell_trap_type is not None:
        st = SPELL_TRAP_TYPE_JA.get(card.spell_trap_type or "")
        if st not in c.spell_trap_type:
            return False
    types = facts.monster_types()
    if any(not (group & types) for group in c.mt_any) or c.mt_none & types:
        return False
    for stat, _, _ in c.stats:
        value = facts.stat(stat)
        lo, hi = c.stat_range(stat)
        if value is None or not lo <= value <= hi:
            return False
    if c.names is not None and not c.names & facts.names:
        return False
    if c.names_not & facts.names:
        return False
    if any(not facts.in_archetype(a) for a in c.archetypes):
        return False
    if any(facts.in_archetype(a) for a in c.archetypes_not):
        return False
    if any(not facts.mentions(name) for name in c.mentions):
        return False
    if c.unknown or c.states or c.states_not:
        return None  # depends on game state or text we do not evaluate here
    return True


def card_matches(f: Filter | None, facts: CardFacts) -> bool | None:
    """True / False, or None when the result depends on things a card alone cannot tell."""
    results = [_conj_matches(c, facts) for c in _satisfiable_dnf(f)]
    if any(r is True for r in results):
        return True
    if any(r is None for r in results):
        return None
    return False
