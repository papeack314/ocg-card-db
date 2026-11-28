"""Role search and resource matching over Effect IRs (contracts/query-api.md).

``IRIndex`` keeps every stored IR in memory (research R6). Search answers "which cards have
an effect like this"; matching answers "what uses what this produces", "what produces what
this needs" and "what triggers on the same occurrence".
"""

import argparse
import dataclasses
import json
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ocg_card_db.ir.filters import CardFacts, Relation, card_matches, relation
from ocg_card_db.ir.model import (
    Action,
    CardEffectIR,
    Condition,
    Effect,
    EventSpec,
    FArchetype,
    Filter,
    FName,
    FrequencyKind,
    ModifierKind,
    Span,
    effect_events,
    iter_effects,
)
from ocg_card_db.ir.repository import CardRecord, IRRepository
from ocg_card_db.ir.vocab import EventType, Verb, Zone, is_subevent, zones_overlap

Strength = Literal["always", "possible", "unknown"]
_RANK: dict[str, int] = {"always": 0, "possible": 1, "unknown": 2}


class _Q(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SummonQuery(_Q):
    method: Literal["fusion", "synchro", "xyz", "link", "ritual"] | None = None
    generic_materials: bool | None = None
    group_contains: Filter | None = None


class CardQuery(_Q):
    filter: Filter | None = None
    summon: SummonQuery | None = None


class EventQuery(_Q):
    event: EventType
    subject: Literal["self", "any"] = "any"


class ActionQuery(_Q):
    role: Literal["action", "cost", "any"] = "any"
    verb: Verb | None = None
    from_zones: list[Zone] = Field(default_factory=list)
    to_zone: Zone | None = None
    object_filter: Filter | None = None


class RestrictionQuery(_Q):
    who: Literal["self", "opponent", "both"] | None = None
    kind: Literal["cannot", "only"] | None = None
    action: str | None = None
    from_zones: list[Zone] = Field(default_factory=list)
    duration: str | None = None


class ModifierQuery(_Q):
    kind: ModifierKind
    damage_to: Literal["self", "opponent", "both"] | None = None


class EffectQuery(_Q):
    kind: list[Literal["ignition", "trigger", "quick", "continuous", "rule"]] = Field(
        default_factory=list
    )
    frequency: FrequencyKind | None = None
    event: EventQuery | None = None
    action: ActionQuery | None = None
    restriction: RestrictionQuery | None = None
    modifier: ModifierQuery | None = None


class RoleQuery(_Q):
    card: CardQuery | None = None
    effect: EffectQuery | None = None


@dataclass(frozen=True, slots=True)
class Reason:
    left: str
    right: str
    rule: str


@dataclass(frozen=True, slots=True)
class SearchHit:
    cid: int
    card_name: str
    effect_label: str | None
    strength: Strength
    reasons: tuple[Reason, ...]
    spans: tuple[Span, ...] = ()


@dataclass(frozen=True, slots=True)
class MatchHit:
    cid: int
    card_name: str
    effect_label: str
    part: str
    strength: Strength
    reasons: tuple[Reason, ...]
    span: Span | None = None


@dataclass(frozen=True, slots=True)
class PartRef:
    cid: int
    effect_label: str
    part: str  # "action:N", "cost:N", "event", "condition"


class QueryError(Exception):
    """A query or part reference is invalid."""


# ---------------------------------------------------------------- helpers

# Default destination of verbs whose IR may leave ``to_zone`` empty.
DEFAULT_TO_ZONE: dict[Verb, Zone] = {
    Verb.SEND_TO_GY: Zone.GY,
    Verb.DISCARD: Zone.GY,
    Verb.MILL: Zone.GY,
    Verb.DESTROY: Zone.GY,
    Verb.RELEASE: Zone.GY,
    Verb.BANISH: Zone.BANISHED,
    Verb.ADD_TO_HAND: Zone.HAND,
    Verb.RETURN_TO_HAND: Zone.HAND,
    Verb.RETURN_TO_DECK: Zone.DECK,
    Verb.RETURN_TO_EXTRA: Zone.EXTRA_DECK,
    Verb.SPECIAL_SUMMON: Zone.MONSTER_ZONE,
    Verb.NORMAL_SUMMON: Zone.MONSTER_ZONE,
    Verb.EQUIP: Zone.SPELL_TRAP_ZONE,
    Verb.SET: Zone.SPELL_TRAP_ZONE,
    Verb.ATTACH_MATERIAL: Zone.XYZ_MATERIAL,
}

# Events an action causes for the object it moves.
VERB_EVENTS: dict[Verb, tuple[EventType, ...]] = {
    Verb.SEND_TO_GY: (EventType.SENT_TO_GY,),
    Verb.DISCARD: (EventType.SENT_TO_GY,),
    Verb.MILL: (EventType.SENT_TO_GY,),
    Verb.DESTROY: (EventType.DESTROYED,),
    Verb.RELEASE: (EventType.RELEASED, EventType.SENT_TO_GY),
    Verb.BANISH: (EventType.BANISHED,),
    Verb.ADD_TO_HAND: (EventType.ADDED_TO_HAND_EXCEPT_DRAW,),
    Verb.RETURN_TO_HAND: (EventType.RETURNED_TO_HAND,),
    Verb.DRAW: (EventType.DRAWN,),
    Verb.SPECIAL_SUMMON: (EventType.SPECIAL_SUMMONED,),
    Verb.NORMAL_SUMMON: (EventType.NORMAL_SUMMONED,),
    Verb.FUSION_SUMMON: (EventType.FUSION_SUMMONED,),
    Verb.SYNCHRO_SUMMON: (EventType.SYNCHRO_SUMMONED,),
    Verb.XYZ_SUMMON: (EventType.XYZ_SUMMONED,),
    Verb.LINK_SUMMON: (EventType.LINK_SUMMONED,),
    Verb.RETURN_TO_EXTRA: (EventType.ADDED_TO_EXTRA_DECK,),
    Verb.SET: (EventType.SET,),
    Verb.EQUIP: (EventType.EQUIPPED,),
    Verb.PLACE: (EventType.PLACED,),
}

_FIELD_LEAVING = {Zone.GY, Zone.BANISHED, Zone.HAND, Zone.DECK, Zone.EXTRA_DECK}

# Events that happen together with a material event of the given summon method.
_SUMMON_OF: dict[str, EventType] = {
    "fusion": EventType.FUSION_SUMMONED,
    "synchro": EventType.SYNCHRO_SUMMONED,
    "xyz": EventType.XYZ_SUMMONED,
    "link": EventType.LINK_SUMMONED,
    "ritual": EventType.RITUAL_SUMMONED,
}
_SUMMON_TYPE: dict[str, str] = {
    "fusion": "fusion",
    "synchro": "synchro",
    "xyz": "xyz",
    "link": "link",
    "ritual": "ritual",
}


_EventEntry = tuple[int, Effect, EventSpec]
_ActionEntry = tuple[int, Effect, str, int, Action]
_CondEntry = tuple[int, Effect, Condition]

# Events each event also counts as (an S summon is also a special summon), and zones each
# zone overlaps (a monster zone is part of the field).
_SUPER_EVENTS: dict[EventType, list[EventType]] = {
    p: [e for e in EventType if is_subevent(p, e)] for p in EventType
}
_OVERLAPPING: dict[Zone, list[Zone]] = {z: [o for o in Zone if zones_overlap(z, o)] for z in Zone}


def produced_events(action: Action, role: str) -> list[EventType]:
    events = list(VERB_EVENTS.get(action.verb, ()))
    if role == "cost" and EventType.SENT_TO_GY in events:
        events.append(EventType.SENT_TO_GY_AS_COST)
    to_zone = action.to_zone or DEFAULT_TO_ZONE.get(action.verb)
    if to_zone in _FIELD_LEAVING and any(zones_overlap(z, Zone.FIELD) for z in action.from_zones):
        events.append(EventType.LEFT_FIELD)
    return events


def _min_strength(*values: Relation | bool | None) -> Strength | None:
    """Combine relations; ``None`` (or ``never``/``False``) means no match."""
    worst = "always"
    for value in values:
        if value in (None, "unknown"):
            value = "unknown"
        elif value is True:
            value = "always"
        elif value in ("never", False):
            return None
        if _RANK[str(value)] > _RANK[worst]:
            worst = str(value)
    return worst  # type: ignore[return-value]


def _moved_side(action: Action) -> str | None:
    """Whose card the action moves, seen from the acting card's controller."""
    return "self" if action.object.ref == "self" else action.object.controller


def _same_side(a: str | None, b: str | None) -> bool:
    """Can a card on side ``a`` be the card on side ``b``?

    Both sides are seen from the controller of each card; a synergy assumes both cards are
    on the same player's side, so 「自分の墓地へ送る」 does not feed
    「相手の墓地のカードを除外する」.
    """
    return a in (None, "either") or b in (None, "either") or a == b


def _card_strength(f: Filter | None, facts: CardFacts) -> Strength | None:
    result = card_matches(f, facts)
    if result is False:
        return None
    return "always" if result else "unknown"


def _effect_actions(effect: Effect) -> Iterator[tuple[str, int, Action]]:
    for i, a in enumerate(effect.costs, start=1):
        yield "cost", i, a
    c = len(effect.costs)
    for choice in effect.choices:
        for a in choice.costs:
            c += 1
            yield "cost", c, a
    for i, a in enumerate(effect.actions, start=1):
        yield "action", i, a
    n = len(effect.actions)
    for choice in effect.choices:
        for a in choice.actions:
            n += 1
            yield "action", n, a
    # 「〜か〜する」: the other actions come last so that existing part numbers stay the same.
    main = [*effect.actions, *(a for choice in effect.choices for a in choice.actions)]
    for a in (alt for action in main for alt in action.alternatives):
        n += 1
        yield "action", n, a


def _tag_reasons(effect: Effect) -> list[Reason]:
    """Tags mark details the IR does not hold: the effect has parts that cannot be judged."""
    tags = sorted({a.pattern for a in effect.annotations})
    return [Reason("annotations", ",".join(tags), "undetermined_parts")] if tags else []


def _all_filters(node: Any) -> Iterator[Any]:
    if isinstance(node, BaseModel):
        yield node
        for name in type(node).model_fields:
            yield from _all_filters(getattr(node, name))
    elif isinstance(node, list):
        for item in node:
            yield from _all_filters(item)


def is_generic(ir: CardEffectIR) -> bool:
    materials = ir.summon.materials
    if materials is None:
        return False
    return not any(isinstance(n, (FArchetype, FName)) for n in _all_filters(materials))


# ---------------------------------------------------------------- index


@dataclass
class IRIndex:
    cards: dict[int, CardRecord]
    irs: dict[int, CardEffectIR]
    facts: dict[int, CardFacts] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for cid, ir in self.irs.items():
            card = self.cards[cid]
            self.facts[cid] = CardFacts.of(
                card,
                aliases=[a.name for a in ir.name_aliases],
                archetypes=[a.name for a in ir.archetypes if a.relation != "text_reference"],
            )
        self._build_lookup()

    def _build_lookup(self) -> None:
        """Lookup tables so that matching visits only candidates (research R16, tasks T088).

        Matching one part against every card was quadratic for producers (each producer
        action was matched against every card); with the tables, a query visits only the
        effects that share an event type or a zone with it.
        """
        self._by_event: dict[EventType, list[_EventEntry]] = {}
        self._by_from_zone: dict[Zone, list[_ActionEntry]] = {}
        self._cond_by_zone: dict[Zone, list[_CondEntry]] = {}
        self._equip_conds: list[_CondEntry] = []
        self._producers_by_event: dict[EventType, list[_ActionEntry]] = {}
        self._producers_by_to_zone: dict[Zone, list[_ActionEntry]] = {}
        for cid, ir in self.irs.items():
            for effect in iter_effects(ir.effects):
                for ev in effect_events(effect):
                    self._by_event.setdefault(ev.event, []).append((cid, effect, ev))
                for role, i, action in _effect_actions(effect):
                    entry = (cid, effect, role, i, action)
                    for z in set(action.from_zones):
                        self._by_from_zone.setdefault(z, []).append(entry)
                    for ev_type in set(produced_events(action, role)):
                        self._producers_by_event.setdefault(ev_type, []).append(entry)
                    to_zone = action.to_zone or DEFAULT_TO_ZONE.get(action.verb)
                    if to_zone is not None:
                        self._producers_by_to_zone.setdefault(to_zone, []).append(entry)
                for c in effect.conditions:
                    if c.kind == "self_equipped_with":
                        self._equip_conds.append((cid, effect, c))
                    elif c.kind == "cards_exist" and c.subject:
                        for z in set(c.subject.zones):
                            self._cond_by_zone.setdefault(z, []).append((cid, effect, c))

    @classmethod
    def load(cls, repo: IRRepository, *, cids: Iterable[int] | None = None) -> IRIndex:
        stored = repo.stored(cids)
        irs = {cid: row.ir for cid, row in stored.items() if row.ir is not None}
        cards = {c.cid: c for c in repo.load_cards(list(irs))}
        return cls(cards, {cid: ir for cid, ir in irs.items() if cid in cards})

    def name(self, cid: int) -> str:
        return self.cards[cid].name

    def _sorted(self, hits: list[Any], limit: int | None) -> list[Any]:
        hits.sort(key=lambda h: (_RANK[h.strength], h.card_name, h.effect_label or ""))
        return hits[:limit] if limit else hits

    # ------------------------------------------------------------ search

    def _card_ok(self, cid: int, q: CardQuery | None) -> tuple[Strength | None, list[Reason]]:
        if q is None:
            return "always", []
        reasons: list[Reason] = []
        strength = _card_strength(q.filter, self.facts[cid])
        if strength is None:
            return None, []
        if q.filter is not None:
            reasons.append(Reason("card", "card.filter", "card_filter"))
        if q.summon is not None:
            ir = self.irs[cid]
            m = ir.summon.materials
            s = q.summon
            if m is None and (s.method or s.generic_materials or s.group_contains):
                return None, []
            if m is not None:
                if s.method and m.method != s.method:
                    return None, []
                if s.generic_materials is not None and is_generic(ir) != s.generic_materials:
                    return None, []
                if s.group_contains is not None:
                    found: Strength | None = None
                    for g in m.group:
                        if g.kind == "contains":
                            r = _min_strength(relation(g.filter, s.group_contains))
                            if r is not None and (found is None or _RANK[r] < _RANK[found]):
                                found = r
                    for slot in m.slots:
                        r = _min_strength(relation(slot.filter, s.group_contains))
                        if r == "always":
                            found = "always"
                    if found is None:
                        return None, []
                    strength = _min_strength(strength, found)
                    reasons.append(Reason("summon.materials", "summon.group_contains", "materials"))
        return strength, reasons

    def _action_ok(self, cid: int, effect: Effect, q: ActionQuery) -> Strength | None:
        best: Strength | None = None
        for role, _, action in _effect_actions(effect):
            if q.role != "any" and role != q.role:
                continue
            if q.verb and action.verb != q.verb:
                continue
            if q.from_zones and not any(
                zones_overlap(a, b) for a in action.from_zones for b in q.from_zones
            ):
                continue
            to_zone = action.to_zone or DEFAULT_TO_ZONE.get(action.verb)
            if q.to_zone and not (to_zone and zones_overlap(to_zone, q.to_zone)):
                continue
            if action.object.ref == "self":
                strength = _card_strength(q.object_filter, self.facts[cid])
            else:
                strength = _min_strength(relation(action.object.filter, q.object_filter))
            if strength is not None and (best is None or _RANK[strength] < _RANK[best]):
                best = strength
        return best

    def _restriction_ok(self, effect: Effect, q: RestrictionQuery) -> bool:
        for r in effect.restrictions:
            if q.who and r.who != q.who:
                continue
            if q.kind and r.kind != q.kind:
                continue
            if q.action and r.action != q.action:
                continue
            if q.duration and r.duration != q.duration:
                continue
            if q.from_zones and not set(q.from_zones) <= set(r.from_zones):
                continue
            return True
        return False

    def _effect_ok(
        self, cid: int, effect: Effect, q: EffectQuery
    ) -> tuple[Strength | None, list[Reason]]:
        reasons: list[Reason] = []
        strength: Strength | None = "always"
        if q.kind and effect.kind not in q.kind:
            return None, []
        if q.event:
            matched = [
                e
                for e in effect_events(effect)
                if is_subevent(e.event, q.event.event)
                and (q.event.subject == "any" or e.subject.ref == "self")
            ]
            if not matched:
                return None, []
            reasons.append(
                Reason(f"event.{matched[0].event}", f"query.{q.event.event}", "event_subsumption")
            )
        if q.action:
            found = self._action_ok(cid, effect, q.action)
            if found is None:
                return None, []
            strength = _min_strength(strength, found)
            reasons.append(Reason("action", "query.action", "action"))
        if q.restriction:
            if not self._restriction_ok(effect, q.restriction):
                return None, []
            reasons.append(Reason("restriction", "query.restriction", "restriction"))
        if q.frequency and not any(f.scope == q.frequency for f in effect.frequencies):
            return None, []
        if q.modifier:
            if not any(
                m.kind == q.modifier.kind
                and (q.modifier.damage_to is None or m.damage_to in (q.modifier.damage_to, "both"))
                for m in effect.modifiers
            ):
                return None, []
            reasons.append(Reason(f"modifier.{q.modifier.kind}", "query.modifier", "modifier"))
        return strength, reasons

    def search(self, query: RoleQuery, *, limit: int | None = None) -> list[SearchHit]:
        hits: list[SearchHit] = []
        for cid, ir in self.irs.items():
            card_strength, card_reasons = self._card_ok(cid, query.card)
            if card_strength is None:
                continue
            if query.effect is None:
                hits.append(
                    SearchHit(cid, self.name(cid), None, card_strength, tuple(card_reasons))
                )
                continue
            for effect in iter_effects(ir.effects):
                strength, reasons = self._effect_ok(cid, effect, query.effect)
                if strength is None:
                    continue
                total = _min_strength(card_strength, strength)
                assert total is not None
                spans = (effect.span,) if effect.span else ()
                hits.append(
                    SearchHit(
                        cid,
                        self.name(cid),
                        effect.label,
                        total,
                        tuple(card_reasons + reasons + _tag_reasons(effect)),
                        spans,
                    )
                )
        return self._sorted(hits, limit)

    # ------------------------------------------------------------ matching

    def effect(self, ref: PartRef) -> Effect:
        ir = self.irs.get(ref.cid)
        if ir is None:
            raise QueryError(f"効果表現がありません (cid={ref.cid})")
        for effect in iter_effects(ir.effects):
            if effect.label == ref.effect_label:
                return effect
        raise QueryError(f"効果 {ref.effect_label} がありません (cid={ref.cid})")

    def action(self, ref: PartRef) -> tuple[str, Action]:
        role, _, index = ref.part.partition(":")
        if role not in ("action", "cost") or not index.isdigit():
            raise QueryError(f"part の形式が正しくありません: {ref.part}")
        for r, i, a in _effect_actions(self.effect(ref)):
            if r == role and i == int(index):
                return r, a
        raise QueryError(f"{ref.part} がありません")

    def _object_vs_card(self, producer_cid: int, action: Action, cid: int) -> Strength | None:
        """Can the object moved by ``action`` (of ``producer_cid``) be the card ``cid``?"""
        if action.object.ref == "self":
            return "always" if producer_cid == cid else None
        if not _same_side(_moved_side(action), "self"):
            return None
        facts = self.facts[cid]
        if action.from_zones and not any(facts.can_be_in(z) for z in action.from_zones):
            return None
        return _card_strength(action.object.filter, facts)

    def _object_vs_filter(
        self, producer_cid: int, action: Action, f: Filter | None
    ) -> Strength | None:
        if action.object.ref == "self":
            return _card_strength(f, self.facts[producer_cid])
        return _min_strength(relation(action.object.filter, f))

    def _event_targets(self, produced: list[EventType]) -> list[_EventEntry]:
        seen: dict[int, _EventEntry] = {}
        for p in produced:
            for e in _SUPER_EVENTS[p]:
                for entry in self._by_event.get(e, ()):
                    seen.setdefault(id(entry[2]), entry)
        return list(seen.values())

    def _event_hits(
        self,
        producer_cid: int,
        action: Action,
        role: str,
        targets: Iterable[_EventEntry] | None = None,
    ) -> Iterator[MatchHit]:
        produced = produced_events(action, role)
        for cid, effect, ev in self._event_targets(produced) if targets is None else targets:
            match = next((p for p in produced if is_subevent(p, ev.event)), None)
            if match is None:
                continue
            if ev.subject.ref == "self":
                strength = self._object_vs_card(producer_cid, action, cid)
            elif not _same_side(_moved_side(action), ev.subject.controller):
                continue
            elif ev.subject.ref in ("cards", "triggering_card"):
                strength = self._object_vs_filter(producer_cid, action, ev.subject.filter)
            else:
                continue
            if strength is None or (cid == producer_cid and ev.subject.ref != "self"):
                continue
            yield MatchHit(
                cid,
                self.name(cid),
                effect.label,
                "event",
                strength,
                (Reason(f"{action.verb}->{match}", f"event.{ev.event}", "event_subsumption"),),
                effect.span,
            )

    def _zone_hits(
        self, producer_cid: int, action: Action, only: tuple[int, Effect] | None = None
    ) -> Iterator[MatchHit]:
        """Effects that take cards from where ``action`` puts them (or count them there).

        ``only`` limits the candidates to one effect (used by producers_for).
        """
        to_zone = action.to_zone or DEFAULT_TO_ZONE.get(action.verb)
        if to_zone is None:
            return
        zones = _OVERLAPPING[to_zone]
        if only is None:
            seen: dict[int, _ActionEntry] = {}
            for z in zones:
                for entry in self._by_from_zone.get(z, ()):
                    seen.setdefault(id(entry[4]), entry)
            actions: Iterable[_ActionEntry] = seen.values()
            conds: dict[int, _CondEntry] = {}
            for z in zones:
                for centry in self._cond_by_zone.get(z, ()):
                    conds.setdefault(id(centry[2]), centry)
            if action.verb == Verb.EQUIP:
                for centry in self._equip_conds:
                    conds.setdefault(id(centry[2]), centry)
            conditions: Iterable[_CondEntry] = conds.values()
        else:
            cid0, effect0 = only
            actions = [
                (cid0, effect0, r, i, a)
                for r, i, a in _effect_actions(effect0)
                if any(z in zones for z in a.from_zones)
            ]
            conditions = [(cid0, effect0, c) for c in effect0.conditions]
        for cid, effect, role, i, other in actions:
            if cid == producer_cid and other is action:
                continue
            if other.object.ref == "self":
                strength = self._object_vs_card(producer_cid, action, cid)
            elif not _same_side(_moved_side(action), other.object.controller):
                continue
            else:
                strength = self._object_vs_filter(producer_cid, action, other.object.filter)
            if strength is None:
                continue
            yield MatchHit(
                cid,
                self.name(cid),
                effect.label,
                f"{role}:{i}",
                strength,
                (Reason(f"{action.verb}.to={to_zone}", f"{other.verb}.from={to_zone}", "zone"),),
                other.span or effect.span,
            )
        for cid, effect, condition in conditions:
            yield from self._condition_hit(producer_cid, action, to_zone, cid, effect, condition)

    def _condition_hit(
        self,
        producer_cid: int,
        action: Action,
        to_zone: Zone,
        cid: int,
        effect: Effect,
        c: Condition,
    ) -> Iterator[MatchHit]:
        subject = c.subject
        if subject and not _same_side(_moved_side(action), subject.controller):
            return
        if c.kind == "self_equipped_with" and action.verb == Verb.EQUIP:
            f = subject.filter if subject else None
            strength = self._object_vs_filter(producer_cid, action, f)
            rule = "equip_condition"
        elif (
            c.kind == "cards_exist"
            and subject
            and any(zones_overlap(to_zone, z) for z in subject.zones)
        ):
            strength = self._object_vs_filter(producer_cid, action, subject.filter)
            rule = "zone_condition"
        else:
            return
        if strength is not None:
            yield MatchHit(
                cid,
                self.name(cid),
                effect.label,
                "condition",
                strength,
                (Reason(f"{action.verb}", f"condition.{c.kind}", rule),),
                c.span or effect.span,
            )

    def consumers_of(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]:
        role, action = self.action(ref)
        hits = list(self._event_hits(ref.cid, action, role)) + list(
            self._zone_hits(ref.cid, action)
        )
        return self._sorted(_dedupe(hits), limit)

    def producers_for(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]:
        target = self.effect(ref)  # validates the reference
        hits: list[MatchHit] = []

        def add(entry: _ActionEntry, hit: MatchHit) -> None:
            cid, effect, role, i, action = entry
            hits.append(
                MatchHit(
                    cid,
                    self.name(cid),
                    effect.label,
                    f"{role}:{i}",
                    hit.strength,
                    hit.reasons,
                    action.span or effect.span,
                )
            )

        if ref.part == "event":
            for ev in effect_events(target):
                wanted = [(ref.cid, target, ev)]
                candidates: dict[int, _ActionEntry] = {}
                for e in EventType:
                    if is_subevent(e, ev.event):
                        for entry in self._producers_by_event.get(e, ()):
                            candidates.setdefault(id(entry[4]), entry)
                for entry in candidates.values():
                    for hit in self._event_hits(entry[0], entry[4], entry[2], wanted):
                        add(entry, hit)
            return self._sorted(_dedupe(hits), limit)

        needed: set[Zone] = set()
        for _, _, a in _effect_actions(target):
            needed.update(a.from_zones)
        equip = False
        for c in target.conditions:
            if c.subject:
                needed.update(c.subject.zones)
            equip = equip or c.kind == "self_equipped_with"
        candidates = {}
        for z in {o for n in needed for o in _OVERLAPPING[n]}:
            for entry in self._producers_by_to_zone.get(z, ()):
                candidates.setdefault(id(entry[4]), entry)
        if equip:
            for entries in self._producers_by_to_zone.values():
                for entry in entries:
                    if entry[4].verb == Verb.EQUIP:
                        candidates.setdefault(id(entry[4]), entry)
        for entry in candidates.values():
            for hit in self._zone_hits(entry[0], entry[4], only=(ref.cid, target)):
                if hit.part == ref.part or (ref.part == "condition" and hit.part == "condition"):
                    add(entry, hit)
        return self._sorted(_dedupe(hits), limit)

    def simultaneous_with(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]:
        effect = self.effect(ref)
        hits: list[MatchHit] = []
        for ev in effect_events(effect):
            for cid, ir in self.irs.items():
                for other in iter_effects(ir.effects):
                    if cid == ref.cid and other.label == ref.effect_label:
                        continue
                    for oev in effect_events(other):
                        strength = self._co_occurs(ref.cid, ev, cid, oev)
                        if strength is not None:
                            hits.append(
                                MatchHit(
                                    cid,
                                    self.name(cid),
                                    other.label,
                                    "event",
                                    strength,
                                    (
                                        Reason(
                                            f"event.{ev.event}",
                                            f"event.{oev.event}",
                                            "same_occurrence",
                                        ),
                                    ),
                                    other.span,
                                )
                            )
        return self._sorted(_dedupe(hits), limit)

    def _pattern_strength(self, cid: int, action: Action, pattern: Action) -> Strength | None:
        """Does ``action`` (of card ``cid``) match ``pattern`` (verb, zones and object)?"""
        if action.verb != pattern.verb:
            return None
        if pattern.from_zones and not any(
            zones_overlap(a, b) for a in action.from_zones for b in pattern.from_zones
        ):
            return None
        to_zone = action.to_zone or DEFAULT_TO_ZONE.get(action.verb)
        if pattern.to_zone and not (to_zone and zones_overlap(to_zone, pattern.to_zone)):
            return None
        return self._object_vs_filter(cid, action, pattern.object.filter)

    def responders_to(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]:
        """Effects that respond to the effect ``ref`` because of what it contains.

        They trigger on 「〜を含む効果が発動した時」 or apply at 「〜を含む効果の処理時」
        (Subject.includes_any), e.g. 《灰流うらら》 against an effect that searches the deck.
        """
        effect = self.effect(ref)
        actions = [a for _, _, a in _effect_actions(effect)]
        hits: list[MatchHit] = []
        for cid, ir in self.irs.items():
            for other in iter_effects(ir.effects):
                for ev in effect_events(other):
                    if ev.event not in (EventType.EFFECT_ACTIVATED, EventType.EFFECT_RESOLVING):
                        continue
                    if ev.subject.ref != "triggering_effect" or not ev.subject.includes_any:
                        continue
                    card = _card_strength(ev.subject.filter, self.facts[ref.cid])
                    if card is None:
                        continue
                    best: Strength | None = None
                    for pattern in ev.subject.includes_any:
                        for action in actions:
                            found = self._pattern_strength(ref.cid, action, pattern)
                            if found is None:
                                continue
                            r = _min_strength(card, found)
                            if r is not None and (best is None or _RANK[r] < _RANK[best]):
                                best = r
                    if best is None:
                        continue
                    hits.append(
                        MatchHit(
                            cid,
                            self.name(cid),
                            other.label,
                            "event",
                            best,
                            (
                                Reason(
                                    f"effect.{ref.effect_label}", f"event.{ev.event}", "includes"
                                ),
                            ),
                            other.span,
                        )
                    )
        return self._sorted(_dedupe(hits), limit)

    def _co_occurs(self, cid_a: int, a: EventSpec, cid_b: int, b: EventSpec) -> Strength | None:
        # A material event co-occurs with the summon of the new monster (subject self of b).
        if (
            a.event == EventType.SENT_TO_GY_AS_MATERIAL
            and a.as_material_for
            and b.subject.ref == "self"
        ):
            summon = _SUMMON_OF[a.as_material_for]
            if is_subevent(summon, b.event):
                return _card_strength(
                    _monster_type_filter(_SUMMON_TYPE[a.as_material_for]), self.facts[cid_b]
                )
            return None
        # This card's own event is also an event "about a card" for b (「〜が特殊召喚された場合」).
        if a.subject.ref == "self" and b.subject.ref in ("cards", "triggering_card"):
            if not (is_subevent(a.event, b.event) or is_subevent(b.event, a.event)):
                return None
            if not _same_side("self", b.subject.controller) or b.by == "opponent":
                return None  # this card's own effect is not the opponent's summon
            return _card_strength(b.subject.filter, self.facts[cid_a])
        # The same kind of occurrence about another card (e.g. both on a special summon).
        if a.subject.ref != "self" and (
            is_subevent(b.event, a.event) or is_subevent(a.event, b.event)
        ):
            return "possible"
        return None


def _monster_type_filter(name: str) -> Filter:
    from pydantic import TypeAdapter

    adapter: TypeAdapter[Filter] = TypeAdapter(Filter)
    return adapter.validate_python({"op": "monster_type", "values": [name]})


def _dedupe(hits: list[MatchHit]) -> list[MatchHit]:
    best: dict[tuple[int, str, str], MatchHit] = {}
    for hit in hits:
        key = (hit.cid, hit.effect_label, hit.part)
        old = best.get(key)
        if old is None or _RANK[hit.strength] < _RANK[old.strength]:
            best[key] = hit
    return list(best.values())


# ---------------------------------------------------------------- commands


def load_query(source: str) -> RoleQuery:
    path = Path(source)
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else source
        data = yaml.safe_load(text)
        return RoleQuery.model_validate(data)
    except (yaml.YAMLError, ValidationError, OSError) as exc:
        raise QueryError(f"クエリの形式が正しくありません: {exc}") from exc


def _span_text(card: CardRecord, span: Span | None) -> str:
    if span is None or span.start is None or span.end is None:
        return ""
    text = card.text if span.source == "text" else (card.pendulum_text or "")
    return text[span.start : span.end]


STRENGTH_LABELS = {"always": "必ず満たす", "possible": "満たし得る", "unknown": "判定不能"}


def _hit_json(hit: SearchHit | MatchHit) -> dict[str, Any]:
    data: dict[str, Any] = {
        "cid": hit.cid,
        "card_name": hit.card_name,
        "effect_label": hit.effect_label,
        "strength": hit.strength,
        "reasons": [dataclasses.asdict(r) for r in hit.reasons],
    }
    if isinstance(hit, MatchHit):
        data["part"] = hit.part
    return data


def run_search(args: argparse.Namespace, repo: IRRepository) -> int:
    try:
        query = load_query(args.query)
    except QueryError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    index = IRIndex.load(repo)
    hits = index.search(query, limit=args.limit)
    if args.json:
        print(json.dumps([_hit_json(h) for h in hits], ensure_ascii=False, indent=2))
        return 0
    print(f"{len(hits)} 件")
    for hit in hits:
        card = index.cards[hit.cid]
        label = f"[{hit.effect_label}]" if hit.effect_label else ""
        print(f"- {hit.card_name} {label} ({STRENGTH_LABELS[hit.strength]})")
        for span in () if getattr(args, "no_text", False) else hit.spans:
            print(f"    {_span_text(card, span)}")
    return 0


def run_match(args: argparse.Namespace, repo: IRRepository) -> int:
    index = IRIndex.load(repo)
    cid = next((c.cid for c in index.cards.values() if c.name == args.card), None)
    if cid is None:
        print(f"エラー: 効果表現のあるカードが見つかりません: {args.card}", file=sys.stderr)
        return 2
    default_part = {
        "consumers": "action:1",
        "producers": "event",
        "simultaneous": "event",
        "responders": "effect",
    }
    ref = PartRef(cid, args.effect, args.part or default_part[args.direction])
    from ocg_card_db.ir.rank import Ranker, active_restrictions, card_ids

    try:
        if args.direction == "consumers":
            hits = index.consumers_of(ref)
        elif args.direction == "producers":
            hits = index.producers_for(ref)
        elif args.direction == "responders":
            hits = index.responders_to(ref)
        else:
            hits = index.simultaneous_with(ref)
        from ocg_card_db.ir.tools import deck_names

        names = [*(getattr(args, "context", []) or []), *deck_names(getattr(args, "deck", None))]
        context = card_ids(index, names)
        restrictions = active_restrictions(index, getattr(args, "restrict", []) or [])
    except QueryError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    ranked = Ranker(index).rank_match(ref, hits, context=context, restrictions=restrictions)
    ranked = ranked[: args.limit]
    if args.json:
        out = []
        for r in ranked:
            item = _hit_json(r.hit)
            item["score"] = round(r.score, 3)
            item["signals"] = [
                {"signal": n, "value": round(v, 3), "why": w} for n, v, w in r.signals
            ]
            out.append(item)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    print(f"{len(hits)} 件 (上位 {len(ranked)} 件を順位の順に表示)")
    for r in ranked:
        hit = r.hit
        reason = "; ".join(f"{x.left} ⇔ {x.right}" for x in hit.reasons)
        strength = STRENGTH_LABELS[hit.strength]
        print(
            f"- {r.score:.2f} {hit.card_name} [{hit.effect_label} {hit.part}] ({strength}) {reason}"
        )
        shown = ("link", "context", "summonable", "restricted")
        why = "、".join(w for n, _, w in r.signals if n in shown)
        if why:
            print(f"    根拠: {why}")
        text = "" if getattr(args, "no_text", False) else _span_text(index.cards[hit.cid], hit.span)
        if text:
            print(f"    {text}")
    return 0
