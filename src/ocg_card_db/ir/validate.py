"""Turn a model-produced card body into a stored document and decide whether it needs review.

research R9: a card needs review when the structure disagrees with the rule-based
preprocessing, when something could not be expressed, when a referenced name is unknown,
or when the represented parts cover less than 90% of the text.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel

from ocg_card_db.ir.model import (
    Action,
    Annotation,
    ArchetypeLink,
    CardBody,
    CardEffectIR,
    Condition,
    Effect,
    FArchetype,
    FName,
    NameAlias,
    Span,
    iter_effects,
)
from ocg_card_db.ir.preprocess import (
    Preprocessed,
    TextRange,
    effect_labels,
    face_up_once_labels,
    limited_labels,
)
from ocg_card_db.ir.vocab import Verb, Zone

COVERAGE_THRESHOLD = 0.9
_IGNORED = re.compile(r"[\s。、・：（）「」●]")


@dataclass(frozen=True, slots=True)
class KnownNames:
    """Card names in the local DB, for resolving references."""

    names: frozenset[str]
    joined: str

    @classmethod
    def of(
        cls, names: Iterator[str] | list[str] | frozenset[str], rubies: Iterable[str] = ()
    ) -> KnownNames:
        """``rubies`` count for archetypes only: 「テオリアライズ」 is the reading of 「予幻」."""
        unique = frozenset(names)
        return cls(unique, "\n".join([*sorted(unique), *sorted(set(rubies))]))

    def has_card(self, name: str) -> bool:
        return name in self.names

    def has_archetype(self, name: str) -> bool:
        return name in self.joined


@dataclass(frozen=True, slots=True)
class Finalized:
    ir: CardEffectIR
    reasons: tuple[str, ...]

    @property
    def status(self) -> str:
        return "needs_review" if self.reasons else "extracted"


def _walk(node: Any) -> Iterator[BaseModel]:
    if isinstance(node, BaseModel):
        yield node
        for name in type(node).model_fields:
            yield from _walk(getattr(node, name))
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _source_text(pre: Preprocessed, source: str) -> str:
    return pre.text if source == "text" else (pre.pendulum_text or "")


def resolve_spans(body: CardBody, pre: Preprocessed) -> list[str]:
    """Replace quotes by offsets in place. Returns problems found."""
    problems: list[str] = []
    for node in _walk(body):
        if not isinstance(node, Span):
            continue
        text = _source_text(pre, node.source)
        if node.quote is not None:
            quote = node.quote.strip()
            index = text.find(quote) if quote else -1
            other: Literal["text", "pendulum_text"] = (
                "pendulum_text" if node.source == "text" else "text"
            )
            if index < 0 and quote and quote in _source_text(pre, other):
                # A pendulum effect quoted without ``source: pendulum_text`` (or the reverse).
                node.source = other
                text = _source_text(pre, other)
                index = text.find(quote)
            if index < 0:
                problems.append(f"span_not_found: {node.quote[:20]}")
                node.start = node.end = None
            else:
                node.start, node.end = index, index + len(quote)
            node.quote = None
        elif node.start is not None and node.end is not None and node.end > len(text):
            problems.append("span_out_of_range")
            node.start = node.end = None
    return problems


def _fill_effect_spans(body: CardBody, pre: Preprocessed) -> None:
    segments = {seg.label: seg.range for seg in pre.segments}
    for effect in body.effects:
        rng = segments.get(effect.label)
        if rng is not None and (effect.span is None or not effect.span.resolved):
            effect.span = Span(source=rng.source, start=rng.start, end=rng.end)


def _enrich(body: CardBody, pre: Preprocessed) -> None:
    """Add facts the rules found but the model left out."""
    if pre.summon_limit is not None:
        body.summon.once_per_turn = True
    have = {(a.name, a.relation) for a in body.archetypes}
    for ref in pre.treated_as_archetypes:
        if (ref.name, "treated_as") not in have:
            body.archetypes.append(ArchetypeLink(name=ref.name, relation="treated_as"))
    aliases = {a.name for a in body.name_aliases}
    for alias in pre.aliases:
        if alias.name not in aliases:
            zones: list[Zone] = []
            phrase = alias.zones_phrase or ""
            if "フィールド" in phrase:
                zones.append(Zone.FIELD)
            if "墓地" in phrase:
                zones.append(Zone.GY)
            body.name_aliases.append(NameAlias(name=alias.name, zones=zones))


def _face_up_once(label: str, pre: Preprocessed) -> bool:
    return label in face_up_once_labels(pre)


@cache
def _catalog_tags() -> frozenset[str]:
    from ocg_card_db.ir.inventory import Catalog

    return Catalog.load().tags


def _is_procedure_segment(seg: Any, pre: Preprocessed) -> bool:
    text = pre.slice(seg.range)
    return "発動" not in text and "特殊召喚できる" in text


def _is_preamble_rule(effect: Effect) -> bool:
    return (
        effect.label == "0"
        and effect.kind == "rule"
        and not (effect.actions or effect.costs or effect.choices or effect.events)
    )


def _is_defined_token(name: str, pre: Preprocessed) -> bool:
    """Tokens such as 「不知火トークン」（…） are defined by the text, not the database."""
    if not name.endswith("トークン"):
        return False
    return any(f"「{name}」（" in (t or "") for t in (pre.text, pre.pendulum_text))


def _coverage(body: CardBody, pre: Preprocessed) -> float:
    covered: list[TextRange] = []
    labels = {e.label for e in body.effects}
    covered += [seg.range for seg in pre.segments if seg.label in labels]
    if body.summon.materials and pre.material_line:
        covered.append(pre.material_line)
    if (
        not body.summon.normal_summonable
        or body.summon.special_only_by
        or body.summon.alt_procedures
    ):
        covered += list(pre.summon_lines)
    if body.summon.once_per_turn and pre.summon_limit is not None:
        covered.append(pre.summon_limit)
    if body.activation_permits:
        covered += list(pre.permit_lines)
    if any(e.frequencies for e in body.effects) or pre.frequencies:
        covered += [c.range for c in pre.frequencies]
    covered += [a.range for a in pre.aliases]
    covered += [r.range for r in pre.treated_as_archetypes]
    covered += list(pre.rule_name_lines)
    # Every quoted part is represented somewhere (e.g. a "0" rule effect before ①).
    covered += [
        TextRange(node.source, node.start, node.end)
        for node in _walk(body)
        if isinstance(node, Span) and node.start is not None and node.end is not None
    ]
    total = 0
    hit = 0
    for source in ("text", "pendulum_text"):
        text = _source_text(pre, source)
        mask = [False] * len(text)
        for r in covered:
            if r.source == source:
                for i in range(r.start, min(r.end, len(text))):
                    mask[i] = True
        for i, ch in enumerate(text):
            if _IGNORED.match(ch):
                continue
            total += 1
            hit += mask[i]
    return 1.0 if total == 0 else hit / total


def check(body: CardBody, pre: Preprocessed, known: KnownNames) -> list[str]:
    reasons: list[str] = []
    labels = [e.label for e in body.effects]
    if len(labels) != len(set(labels)):
        reasons.append("duplicate_effect_label")
    expected = effect_labels(pre)
    if "0" not in expected and any(_is_preamble_rule(e) for e in body.effects):
        # Rule lines before ① (「このカードは融合・X・L召喚の素材にできない」) as a "0" rule effect.
        expected = ("0", *expected)
    if body.summon.alt_procedures:
        # 「①：〜場合、このカードは手札から特殊召喚できる」 is a summon procedure, not an effect.
        procedures = {seg.label for seg in pre.segments if _is_procedure_segment(seg, pre)}
        expected = tuple(x for x in expected if x not in procedures or x in labels)
    if sorted(set(labels)) != sorted(expected):
        reasons.append(f"effect_labels_mismatch: expected {list(expected)} got {labels}")

    rule_scopes = limited_labels(pre)
    activation_limited = any(c.target == "card_activation" for c in pre.frequencies)
    procedures = {
        label for c in pre.frequencies if c.target == "summon_procedure" for label in c.labels
    }
    chained = {
        label
        for c in pre.frequencies
        if c.target == "effect" and c.scope == "per_chain"
        for label in c.labels
    }
    for effect in body.effects:
        rule = rule_scopes.get(effect.label)
        scopes = {f.scope for f in effect.frequencies}
        nested = {f.scope for e in iter_effects([effect]) for f in e.frequencies}
        got = ",".join(sorted(scopes)) or "None"
        if rule is not None and rule not in scopes:
            reasons.append(f"frequency_mismatch: {effect.label} expected {rule} got {got}")
        if _face_up_once(effect.label, pre) and "while_face_up_once" not in nested:
            # 「表側表示で存在する限り１度だけ」 is a limit of its own, besides 「このカード名の…」.
            reasons.append(
                f"frequency_mismatch: {effect.label} expected while_face_up_once got {got}"
            )
        if effect.label in chained and "per_chain" not in scopes:
            reasons.append(f"frequency_mismatch: {effect.label} expected per_chain got {got}")
        if rule is not None:
            continue
        for scope in sorted(scopes & {"name_per_turn", "per_duel"}):
            if scope == "name_per_turn" and f"procedure:{effect.label}" in procedures:
                # 「①の方法による特殊召喚は１ターンに１度」: effect ① is that procedure.
                continue
            if scope == "name_per_turn" and activation_limited:
                # 「このカード名のカードは１ターンに１枚しか発動できない」 limits the activation.
                continue
            reasons.append(f"frequency_mismatch: {effect.label} expected none got {scope}")

    granted = [e.label for e in iter_effects(body.effects)]
    if len(granted) != len(set(granted)) and len(labels) == len(set(labels)):
        reasons.append("duplicate_granted_effect_label")

    materials = body.summon.materials
    only_extra_sources = (
        materials is not None
        and not materials.slots
        and not materials.group
        and materials.min is None
        and bool(materials.extra_sources)
    )
    if not only_extra_sources and bool(pre.material_line) != bool(materials):
        reasons.append("material_mismatch")

    if body.unsupported:
        reasons.append(f"unsupported: {len(body.unsupported)}")

    # Free-text escapes hide gaps (vocabulary.md rule 4): verb other, condition other, unknown tags.
    tags = _catalog_tags()
    for node in _walk(body):
        if isinstance(node, Action) and node.verb == Verb.OTHER:
            reasons.append("unsupported_verb_other")
        elif isinstance(node, Condition) and node.kind == "other":
            reasons.append("unsupported_condition_other")
        elif isinstance(node, Annotation) and node.pattern not in tags:
            reasons.append(f"unknown_tag: {node.pattern}")

    for node in _walk(body):
        if isinstance(node, FName) and not known.has_card(node.name):
            if _is_defined_token(node.name, pre):
                continue
            reasons.append(f"unresolved_card: {node.name}")
        elif isinstance(node, FArchetype) and not known.has_archetype(node.name):
            reasons.append(f"unresolved_archetype: {node.name}")

    coverage = _coverage(body, pre)
    if coverage < COVERAGE_THRESHOLD:
        reasons.append(f"low_coverage: {coverage:.2f}")
    return reasons


def _disambiguate_labels(body: CardBody) -> None:
    """Rename repeated labels ("0", "0" → "0", "0#2") so each effect stays addressable."""
    seen: dict[str, int] = {}
    for effect in body.effects:
        seen[effect.label] = seen.get(effect.label, 0) + 1
        if seen[effect.label] > 1:
            effect.label = f"{effect.label}#{seen[effect.label]}"


def finalize(body: CardBody, pre: Preprocessed, source_hash: str, known: KnownNames) -> Finalized:
    """Resolve spans, add rule-based facts, check, and build the stored document."""
    work = body.model_copy(deep=True)
    reasons = resolve_spans(work, pre)
    _fill_effect_spans(work, pre)
    _enrich(work, pre)
    reasons += check(work, pre, known)
    _disambiguate_labels(work)
    ir = CardEffectIR.model_validate({**work.model_dump(mode="python"), "source_hash": source_hash})
    return Finalized(ir, tuple(dict.fromkeys(reasons)))


def rules_only(
    cid: int, pre: Preprocessed, source_hash: str, *, normal_summonable: bool
) -> CardEffectIR:
    """Document for a card without effects (normal monsters): no model call needed."""
    body = CardBody(cid=cid)
    body.summon.normal_summonable = normal_summonable
    _enrich(body, pre)
    return CardEffectIR.model_validate(
        {**body.model_dump(mode="python"), "source_hash": source_hash}
    )
