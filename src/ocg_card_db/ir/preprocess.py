"""Rule-based preprocessing of card texts (research R3).

Everything here is deterministic and returns character offsets into the card text, so
the result can be given to the language model as pre-segmented input and used later to
check the model's output.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

Source = Literal["text", "pendulum_text"]
FrequencyScope = Literal["name_per_turn", "card_per_turn", "per_duel", "per_chain"]

_MARKERS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_EXTRA_DECK_TYPES = frozenset({"融合", "シンクロ", "エクシーズ", "リンク"})
_ZEN_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")

_EFFECT_START = re.compile(rf"(?:^|(?<=。))([{_MARKERS}])：", re.MULTILINE)
_QUOTE = re.compile(r"「([^「」]+)」")
_ACTIVATION = re.compile(r"発動(?:できる|する)。")
_SENTENCE = re.compile(r"[^。\n]+。?")
_LABELS = re.compile(rf"[{_MARKERS}]+")
_PERMIT = re.compile(
    r"このカードの発動は手札からもできる|セットしたターンでも発動できる|"
    r"セットしたターンに発動する事もできる|手札から発動する事もできる"
)
_NAME_SUMMON_LIMIT = re.compile(r"^自分は「[^」]+」を１ターンに１度しか特殊召喚でき")


@dataclass(frozen=True, slots=True)
class TextRange:
    source: Source
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Segment:
    """One numbered (or unnumbered) effect."""

    label: str
    range: TextRange
    activation_end: int | None
    """Offset just after 「…発動できる。」/「…発動する。」, separating condition and body."""


@dataclass(frozen=True, slots=True)
class FrequencyClause:
    scope: FrequencyScope
    labels: tuple[str, ...]
    """Effect labels the limit applies to. Empty means every effect of that source."""
    count: int
    shared: bool
    """True for 「いずれか１つしか」: the listed effects share one use."""
    range: TextRange
    target: Literal["effect", "card_activation", "summon_procedure"] = "effect"


@dataclass(frozen=True, slots=True)
class Reference:
    name: str
    range: TextRange


@dataclass(frozen=True, slots=True)
class Alias:
    name: str
    zones_phrase: str | None
    range: TextRange


@dataclass(frozen=True, slots=True)
class Preprocessed:
    cid: int
    text: str
    pendulum_text: str | None
    segments: tuple[Segment, ...]
    frequencies: tuple[FrequencyClause, ...]
    material_line: TextRange | None
    summon_lines: tuple[TextRange, ...]
    aliases: tuple[Alias, ...]
    treated_as_archetypes: tuple[Reference, ...]
    references: tuple[Reference, ...]
    has_effects: bool
    notes: tuple[str, ...] = field(default=())
    summon_limit: TextRange | None = None
    """「自分は「このカード名」を１ターンに１度しか特殊召喚できない」."""
    permit_lines: tuple[TextRange, ...] = ()
    """「このカードの発動は手札からもできる」「セットしたターンでも発動できる」."""
    rule_name_lines: tuple[TextRange, ...] = ()
    """Whole sentences 「このカード名はルール上「X」カードとしても扱う」.

    Both archetype and name aliases; only the quoted names are in the other fields.
    """

    def slice(self, r: TextRange) -> str:
        source = self.text if r.source == "text" else (self.pendulum_text or "")
        return source[r.start : r.end]


@dataclass(frozen=True, slots=True)
class CardInput:
    cid: int
    name: str
    text: str
    pendulum_text: str | None = None
    monster_types: frozenset[str] = frozenset()
    is_monster: bool = True


def normalize(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "")


def marker_label(marker: str, *, pendulum: bool = False) -> str:
    number = str(_MARKERS.index(marker) + 1)
    return f"P{number}" if pendulum else number


def _labels_in(phrase: str, *, pendulum: bool) -> tuple[str, ...]:
    labels: list[str] = []
    for run in _LABELS.findall(phrase):
        labels.extend(marker_label(m, pendulum=pendulum) for m in run)
    return tuple(labels)


def _count(phrase: str) -> int:
    match = re.search(r"([０-９0-9]+)(?:度|回)", phrase)
    return int(match.group(1).translate(_ZEN_DIGITS)) if match else 1


def _parse_name_clause(
    sentence: str, start: int, source: Source, *, pendulum: bool
) -> list[FrequencyClause]:
    """Parse one 「このカード名の…」 sentence into frequency clauses."""
    clauses: list[FrequencyClause] = []
    rng = TextRange(source, start, start + len(sentence))
    body = sentence.removeprefix("このカード名の")
    # Parts are joined by 「〜ず、」 or 「〜、このカード名の」.
    parts = re.split(r"(?<=ず)、|、このカード名の", body)
    for part in parts:
        if "カードは" in part and "枚しか発動でき" in part:
            clauses.append(
                FrequencyClause("name_per_turn", (), 1, False, rng, target="card_activation")
            )
            continue
        target: Literal["effect", "summon_procedure"] = (
            "summon_procedure" if "特殊召喚は" in part else "effect"
        )
        labels = _labels_in(part.split("効果")[0].split("方法")[0], pendulum=pendulum)
        if target == "summon_procedure":
            labels = tuple(f"procedure:{label}" for label in labels)
        if "同一チェーン上では" in part:
            clauses.append(FrequencyClause("per_chain", labels, 1, False, rng, target=target))
        if "デュエル中に" in part:
            clauses.append(FrequencyClause("per_duel", labels, 1, False, rng, target=target))
        elif "１ターンに" in part or "1ターンに" in part:
            clauses.append(
                FrequencyClause(
                    "name_per_turn", labels, _count(part), "いずれか" in part, rng, target=target
                )
            )
    return clauses


def _sentences(text: str, start: int, end: int) -> Iterable[tuple[int, str]]:
    for match in _SENTENCE.finditer(text, start, end):
        yield match.start(), match.group(0)


def _preamble_parts(text: str, start: int, end: int) -> Iterable[tuple[int, str]]:
    """Sentences of the preamble; a sentence with a per-name summon limit is split at 「ず、」."""
    for offset, sentence in _sentences(text, start, end):
        if "」を１ターンに１度しか特殊召喚でき" not in sentence:
            yield offset, sentence
            continue
        pos = 0
        for match in re.finditer(r"(?<=ず)、", sentence):
            yield offset + pos, sentence[pos : match.start()]
            pos = match.end()
        yield offset + pos, sentence[pos:]


def _segments(text: str, source: Source, *, pendulum: bool) -> tuple[list[Segment], int]:
    """Split ``text`` into numbered effects. Returns segments and the preamble end."""
    starts = list(_EFFECT_START.finditer(text))
    segments: list[Segment] = []
    for i, match in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        end = len(text[:end].rstrip("\n"))
        activation = _ACTIVATION.search(text, match.end(), end)
        segments.append(
            Segment(
                marker_label(match.group(1), pendulum=pendulum),
                TextRange(source, match.start(), end),
                activation.end() if activation else None,
            )
        )
    preamble_end = starts[0].start() if starts else len(text)
    return segments, preamble_end


def preprocess(card: CardInput) -> Preprocessed:
    text = normalize(card.text)
    ptext = normalize(card.pendulum_text) if card.pendulum_text else None
    notes: list[str] = []

    segments, preamble_end = _segments(text, "text", pendulum=False)
    frequencies: list[FrequencyClause] = []
    summon_lines: list[TextRange] = []
    aliases: list[Alias] = []
    treated: list[Reference] = []

    is_normal = "通常" in card.monster_types and "効果" not in card.monster_types
    material_line: TextRange | None = None
    first_line_end = text.find("\n")
    if card.monster_types & _EXTRA_DECK_TYPES and text:
        end = first_line_end if first_line_end >= 0 else len(text)
        if not text[:end].endswith("。"):
            material_line = TextRange("text", 0, end)

    preamble_start = material_line.end if material_line else 0
    unclaimed: list[TextRange] = []
    summon_limit: TextRange | None = None
    permit_lines: list[TextRange] = []
    rule_name_lines: list[TextRange] = []
    for offset, sentence in _preamble_parts(text, preamble_start, preamble_end):
        rng = TextRange("text", offset, offset + len(sentence))
        if _NAME_SUMMON_LIMIT.match(sentence):
            summon_limit = rng
        elif _PERMIT.search(sentence):
            permit_lines.append(rng)
        elif sentence.startswith("その") and "効果は" in sentence:
            # Old wording: 「…特殊召喚できず、その②の効果は１ターンに１度しか使用できない」.
            frequencies.extend(_parse_name_clause(sentence, offset, "text", pendulum=False))
        elif sentence.startswith("このカード名の"):
            frequencies.extend(_parse_name_clause(sentence, offset, "text", pendulum=False))
        elif "ルール上" in sentence and ("としても扱う" in sentence or "として扱う" in sentence):
            # 「このカード名はルール上「X」として扱う」 (no 「も」) is a name alias too.
            rule_name_lines.append(rng)
            quoted = [
                Reference(q.group(1), TextRange("text", offset + q.start(1), offset + q.end(1)))
                for q in _QUOTE.finditer(sentence)
            ]
            if "カードとしても扱う" in sentence:
                treated.extend(quoted)
            else:
                aliases.extend(Alias(ref.name, None, rng) for ref in quoted)
        elif (
            "召喚できない" in sentence
            or "召喚できず" in sentence
            or ("特殊召喚" in sentence and ("のみ" in sentence or sentence.startswith("●")))
            or ("召喚は" in sentence and "しか行え" in sentence)
            or ("召喚する場合" in sentence and ("素材" in sentence or "として扱う" in sentence))
            or "重ねてX召喚する事もできる" in sentence
        ):
            summon_lines.append(rng)
        elif (
            summon_lines
            and summon_lines[-1].end == offset
            and sentence.endswith("特殊召喚できる。")
        ):
            # 「このカードは通常召喚できない。〜の効果で特殊召喚できる。」: how it is summoned.
            summon_lines.append(rng)
        elif sentence.strip():
            unclaimed.append(rng)

    for seg in segments:
        seg_text = text[seg.range.start : seg.range.end]
        # Only the effect head 「①：１ターンに１度、」, not a granted 「●…：１ターンに１度」.
        if re.match(rf"[{_MARKERS}]：１ターンに([０-９0-9])度", seg_text):
            frequencies.append(
                FrequencyClause("card_per_turn", (seg.label,), _count(seg_text), False, seg.range)
            )
        alias = re.search(
            r"このカードのカード名は、?((?:[^「。]*)に存在する限り)?「([^」]+)」として扱う",
            seg_text,
        )
        if alias:
            aliases.append(
                Alias(
                    alias.group(2),
                    alias.group(1),
                    TextRange(
                        "text", seg.range.start + alias.start(), seg.range.start + alias.end()
                    ),
                )
            )

    # Old cards: effects without numbering.
    if not segments and unclaimed and not is_normal:
        start = unclaimed[0].start
        end = unclaimed[-1].end
        segments.append(Segment("0", TextRange("text", start, end), None))
        notes.append("unnumbered_effect")

    if ptext:
        p_segments, p_preamble_end = _segments(ptext, "pendulum_text", pendulum=True)
        for offset, sentence in _sentences(ptext, 0, p_preamble_end):
            if sentence.startswith("このカード名の"):
                frequencies.extend(
                    _parse_name_clause(sentence, offset, "pendulum_text", pendulum=True)
                )
        if not p_segments and ptext.strip():
            p_segments.append(Segment("P0", TextRange("pendulum_text", 0, len(ptext)), None))
            notes.append("unnumbered_pendulum_effect")
        segments.extend(p_segments)

    references = [
        Reference(m.group(1), TextRange("text", m.start(1), m.end(1)))
        for m in _QUOTE.finditer(text)
    ]
    if ptext:
        references.extend(
            Reference(m.group(1), TextRange("pendulum_text", m.start(1), m.end(1)))
            for m in _QUOTE.finditer(ptext)
        )

    return Preprocessed(
        cid=card.cid,
        text=text,
        pendulum_text=ptext,
        segments=tuple(segments),
        frequencies=tuple(frequencies),
        material_line=material_line,
        summon_lines=tuple(summon_lines),
        aliases=tuple(aliases),
        treated_as_archetypes=tuple(treated),
        references=tuple(references),
        has_effects=bool(segments),
        notes=tuple(notes),
        summon_limit=summon_limit,
        permit_lines=tuple(permit_lines),
        rule_name_lines=tuple(rule_name_lines),
    )


def effect_labels(pre: Preprocessed) -> tuple[str, ...]:
    return tuple(seg.label for seg in pre.segments)


def face_up_once_labels(pre: Preprocessed) -> tuple[str, ...]:
    """Labels of effects with 「表側表示で存在する限り１度だけ」.

    This is a limit of its own, in addition to 「このカード名の…１ターンに１度」.
    """
    return tuple(seg.label for seg in pre.segments if "限り１度だけ" in pre.slice(seg.range))


def limited_labels(pre: Preprocessed) -> dict[str, FrequencyScope]:
    """Map each effect label to the frequency scope the rules found for it."""
    result: dict[str, FrequencyScope] = {}
    for clause in pre.frequencies:
        if clause.target != "effect":
            continue
        labels = clause.labels or tuple(
            seg.label for seg in pre.segments if (seg.range.source == clause.range.source)
        )
        for label in labels:
            if clause.scope != "per_chain":
                result.setdefault(label, clause.scope)
    return result
