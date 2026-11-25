"""Inventory of expression types over card texts, without calling a model (spec FR-050).

Each sentence of a card text is matched against the catalog of expression types
(``catalog.yaml``). Matching runs on a normalized sentence: quoted names become 「X」 and numbers
become Ｎ, so a pattern is written once for every card name and count. What no pattern covers is
the *rest*; sentences with enough rest are counted as unmatched, and the rest fragments are listed
by frequency to show which types the catalog still lacks.
"""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import yaml

from ocg_card_db.ir.preprocess import normalize
from ocg_card_db.ir.repository import CardRecord

PatternKind = Literal["field", "tag", "glue"]
KINDS: tuple[PatternKind, ...] = ("field", "tag", "glue")

MIN_FRAGMENT = 2
"""Rest runs shorter than this are ignored (a stray particle)."""
MIN_REST = 3
"""A sentence is unmatched when its rest fragments add up to at least this many characters."""

_QUOTED = re.compile(r"「[^「」]*(?:「[^「」]*」[^「」]*)*」")
_NUMBER = re.compile(r"[０-９0-9]+")
_SYNONYMS = (
    # Old wordings with the same rule meaning as the current ones.
    (re.compile(r"ライフポイント|ライフ(?=に|を|が|の|は)"), "LP"),
)
_LETTERS = str.maketrans(
    # Full-width A-Z (U+FF21..U+FF3A) and a-z (U+FF41..U+FF5A) to ASCII.
    {chr(c): chr(c - 0xFEE0) for c in [*range(0xFF21, 0xFF3B), *range(0xFF41, 0xFF5B)]}
)
_SENTENCE = re.compile(r"[^。\n]+。?")
_HEAD = re.compile(r"^(?:[①-⑳]|Ｐ?[①-⑳])：|^●")
_PUNCT = re.compile(r"[、。・：（）()\s]+")


class CatalogError(Exception):
    """The catalog file is invalid."""


@dataclass(frozen=True, slots=True)
class Pattern:
    name: str
    regex: str
    kind: PatternKind
    element: str = ""
    """The Effect IR element it maps to (for kind field), or what the tag stands for."""
    tag: str = ""
    """kind tag: the tag name used in ``Effect.annotations`` (several patterns may share one)."""


@dataclass(frozen=True)
class Catalog:
    version: int
    patterns: tuple[Pattern, ...]

    @cached_property
    def tags(self) -> frozenset[str]:
        """Tag names allowed in ``Effect.annotations``."""
        return frozenset(p.tag for p in self.patterns if p.kind == "tag")

    @cached_property
    def compiled(self) -> tuple[tuple[Pattern, re.Pattern[str]], ...]:
        return tuple((p, re.compile(p.regex)) for p in self.patterns)

    @classmethod
    def load(cls, path: Path | None = None) -> Catalog:
        if path is None:
            raw = resources.files("ocg_card_db.ir").joinpath("catalog.yaml").read_text("utf-8")
        else:
            raw = path.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise CatalogError(f"目録を読めません: {exc}") from exc
        patterns: list[Pattern] = []
        seen: set[str] = set()
        for item in data.get("patterns") or []:
            name, regex, kind = item.get("name"), item.get("regex"), item.get("kind")
            if not name or not regex:
                raise CatalogError(f"name と regex が必要です: {item}")
            if kind not in KINDS:
                raise CatalogError(f"kind は {', '.join(KINDS)} のいずれかです: {name}")
            if name in seen:
                raise CatalogError(f"型の名前が重複しています: {name}")
            try:
                re.compile(regex)
            except re.error as exc:
                raise CatalogError(f"正規表現が正しくありません ({name}): {exc}") from exc
            if kind == "tag" and not item.get("tag"):
                raise CatalogError(f"kind tag には tag (タグの名前) が必要です: {name}")
            seen.add(name)
            patterns.append(
                Pattern(name, regex, kind, item.get("element", ""), item.get("tag", "") or "")
            )
        return cls(int(data.get("version", 0)), tuple(patterns))


@dataclass(frozen=True, slots=True)
class Sentence:
    cid: int
    source: Literal["text", "pendulum_text"]
    text: str


def normalize_fragment(text: str) -> str:
    """Hide card names and numbers: 「架空竜」を３体 → 「X」をＮ体.

    Full-width Latin letters become ASCII before numbers become the full-width Ｎ marker, and old
    wordings become the current ones (ライフポイント → LP).
    """
    text = _QUOTED.sub("「X」", text).translate(_LETTERS)
    for pattern, current in _SYNONYMS:
        text = pattern.sub(current, text)
    return _NUMBER.sub("Ｎ", text)


def sentences(card: CardRecord) -> list[Sentence]:
    """Sentences of the card text and the pendulum text, without the ①： / ● heads."""
    found: list[Sentence] = []
    sources: tuple[tuple[Literal["text", "pendulum_text"], str | None], ...] = (
        ("text", card.text),
        ("pendulum_text", card.pendulum_text),
    )
    for source, raw in sources:
        for match in _SENTENCE.finditer(normalize(raw)):
            text = _HEAD.sub("", match.group(0).strip())
            if text:
                found.append(Sentence(card.cid, source, text))
    return found


def match_sentence(text: str, catalog: Catalog) -> tuple[list[str], list[str]]:
    """Return the matched type names (field and tag, in catalog order) and the rest fragments."""
    norm = normalize_fragment(text)
    covered = [False] * len(norm)
    names: list[str] = []
    for pattern, regex in catalog.compiled:
        hit = False
        for m in regex.finditer(norm):
            if m.end() > m.start():
                hit = True
                for i in range(m.start(), m.end()):
                    covered[i] = True
        if hit and pattern.kind != "glue" and pattern.name not in names:
            names.append(pattern.name)
    rest_text = "".join(" " if c else ch for ch, c in zip(norm, covered, strict=True))
    rest = [f for f in _PUNCT.split(rest_text) if len(f) >= MIN_FRAGMENT]
    return names, rest


def _occurrences(text: str, catalog: Catalog) -> Counter[str]:
    norm = normalize_fragment(text)
    counts: Counter[str] = Counter()
    for pattern, regex in catalog.compiled:
        if pattern.kind != "glue":
            n = sum(1 for m in regex.finditer(norm) if m.end() > m.start())
            if n:
                counts[pattern.name] += n
    return counts


@dataclass(frozen=True, slots=True)
class Fragment:
    fragment: str
    cards: int
    sentences: int
    examples: tuple[str, ...]


@dataclass
class InventoryResult:
    cards: int = 0
    sentences: int = 0
    unmatched: int = 0
    cards_by_pattern: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    occurrences: Counter[str] = field(default_factory=Counter)
    card_patterns: dict[int, Counter[str]] = field(default_factory=dict)
    fragment_cards: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    fragment_sentences: Counter[str] = field(default_factory=Counter)
    fragment_examples: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @property
    def unmatched_rate(self) -> float:
        return self.unmatched / self.sentences if self.sentences else 0.0

    def top_fragments(self, limit: int | None = None) -> list[Fragment]:
        ranked = sorted(
            self.fragment_cards,
            key=lambda f: (-len(self.fragment_cards[f]), -self.fragment_sentences[f], -len(f), f),
        )
        return [
            Fragment(
                f,
                len(self.fragment_cards[f]),
                self.fragment_sentences[f],
                tuple(self.fragment_examples[f]),
            )
            for f in ranked[:limit]
        ]


def inventory(
    cards: Iterable[CardRecord], catalog: Catalog, *, examples: int = 3
) -> InventoryResult:
    result = InventoryResult()
    for card in cards:
        result.cards += 1
        per_card: Counter[str] = Counter()
        for sentence in sentences(card):
            result.sentences += 1
            names, rest = match_sentence(sentence.text, catalog)
            per_card += _occurrences(sentence.text, catalog)
            for name in names:
                result.cards_by_pattern[name].add(card.cid)
            if sum(len(f) for f in rest) >= MIN_REST:
                result.unmatched += 1
            for fragment in rest:
                result.fragment_cards[fragment].add(card.cid)
                result.fragment_sentences[fragment] += 1
                if len(result.fragment_examples[fragment]) < examples:
                    result.fragment_examples[fragment].append(card.name)
        result.occurrences += per_card
        result.card_patterns[card.cid] = per_card
    return result


def write_report(
    result: InventoryResult, catalog: Catalog, out_dir: Path, *, top: int = 500
) -> tuple[Path, Path]:
    """Write ``summary.json`` (counts only, no card text) and ``fragments.tsv`` (rest fragments).

    The fragments file quotes card texts, so it must be written outside the repository.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    patterns: dict[str, Any] = {
        p.name: {
            "kind": p.kind,
            "element": p.element,
            "cards": len(result.cards_by_pattern.get(p.name, ())),
            "occurrences": result.occurrences.get(p.name, 0),
        }
        for p in catalog.patterns
        if p.kind != "glue"
    }
    summary = {
        "catalog_version": catalog.version,
        "cards": result.cards,
        "sentences": result.sentences,
        "unmatched": result.unmatched,
        "unmatched_rate": round(result.unmatched_rate, 4),
        "patterns": patterns,
    }
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    details_path = out_dir / "fragments.tsv"
    lines = ["cards\tsentences\tfragment\texamples"]
    for f in result.top_fragments(top):
        lines.append(f"{f.cards}\t{f.sentences}\t{f.fragment}\t{' / '.join(f.examples)}")
    details_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary_path, details_path


def unused_patterns(result: InventoryResult, catalog: Catalog) -> Sequence[str]:
    return [
        p.name
        for p in catalog.patterns
        if p.kind != "glue" and not result.cards_by_pattern.get(p.name)
    ]
