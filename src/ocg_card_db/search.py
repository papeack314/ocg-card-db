"""Card search by text and properties (no effect IR).

The tool for an LLM agent looking for synergies (.claude/skills/synergy): regular expressions
on names and texts, combined with property filters (card type, attribute, race, level, monster
types ...). Effects are split by their numbers (①②...) and an optional 「〜時に発動できる」
trigger effect is marked as one that can miss its timing.
"""

from __future__ import annotations

import argparse
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from ocg_card_db.public_decks import Adoption, DeckCards, DeckRef, cooccurrence

EXTRA_DECK_TYPES = frozenset({"融合", "シンクロ", "エクシーズ", "リンク"})
CARD_TYPES = {"monster": "モンスター", "spell": "魔法", "trap": "罠"}


@dataclass(frozen=True, slots=True)
class Card:
    cid: int
    name: str
    card_type: str  # モンスター / 魔法 / 罠
    text: str
    ruby: str | None = None
    spell_trap_type: str | None = None  # 通常 / 速攻 / 永続 / 装備 / フィールド / 儀式 / カウンター
    attribute: str | None = None
    race: str | None = None
    level: int | None = None
    rank: int | None = None
    link: int | None = None
    atk: int | None = None
    def_: int | None = None
    atk_raw: str | None = None
    def_raw: str | None = None
    pendulum_scale: int | None = None
    pendulum_text: str | None = None
    monster_types: frozenset[str] = field(default_factory=frozenset)
    link_markers: tuple[str, ...] = ()

    @property
    def extra_deck(self) -> bool:
        return bool(self.monster_types & EXTRA_DECK_TYPES)

    def summary(self) -> str:
        """「闇属性 / 魔法使い族 / 効果・チューナー / レベル4 / 攻1800 / 守1800」 etc."""
        if self.card_type != "モンスター":
            return f"{self.spell_trap_type or ''}{self.card_type}"
        stats: list[str] = []
        for label, value in (("レベル", self.level), ("ランク", self.rank), ("リンク", self.link)):
            if value is not None:
                stats.append(f"{label}{value}")
        stats.append(f"攻{self.atk_raw if self.atk is None else self.atk}")
        if self.link is None:
            stats.append(f"守{self.def_raw if self.def_ is None else self.def_}")
        if self.pendulum_scale is not None:
            stats.append(f"Pスケール{self.pendulum_scale}")
        if self.link_markers:
            stats.append("マーカー" + "・".join(self.link_markers))
        kinds = "・".join(sorted(self.monster_types))
        return " / ".join(x for x in (self.attribute, self.race, kinds, *stats) if x)

    def full_text(self) -> str:
        return self.text + (f"\n[P] {self.pendulum_text}" if self.pendulum_text else "")


# ---------------------------------------------------------------- loading

_QUERY = """
SELECT c.cid, c.name, c.ruby, t.name, coalesce(c.text, ''), s.name,
       a.name, sp.name, m.level, m.rank, m.link, m.atk, m.def, m.atk_raw, m.def_raw,
       m.pendulum_scale, m.pendulum_text,
       (SELECT array_agg(mt.name ORDER BY mt.id) FROM card_monster_types cm
          JOIN monster_types mt ON mt.id = cm.monster_type_id WHERE cm.cid = c.cid),
       (SELECT array_agg(d.name ORDER BY d.id) FROM card_link_markers lm
          JOIN link_directions d ON d.id = lm.direction_id WHERE lm.cid = c.cid)
FROM cards c
JOIN card_types t ON t.id = c.card_type_id
LEFT JOIN spell_trap_effects s ON s.id = c.spell_trap_effect_id
LEFT JOIN monsters m ON m.cid = c.cid
LEFT JOIN attributes a ON a.id = m.attribute_id
LEFT JOIN species sp ON sp.id = m.species_id
"""


def load_cards(conn: psycopg.Connection[tuple[object, ...]]) -> list[Card]:
    """All cards, newest first (cid order follows the official database)."""
    rows = conn.execute(_QUERY + " ORDER BY c.cid DESC").fetchall()
    return [_card(r) for r in rows]


def _card(r: Sequence[Any]) -> Card:
    return Card(
        cid=int(r[0]),
        name=str(r[1]),
        ruby=r[2],
        card_type=str(r[3]),
        text=str(r[4]),
        spell_trap_type=r[5],
        attribute=r[6],
        race=r[7],
        level=r[8],
        rank=r[9],
        link=r[10],
        atk=r[11],
        def_=r[12],
        atk_raw=r[13],
        def_raw=r[14],
        pendulum_scale=r[15],
        pendulum_text=r[16],
        monster_types=frozenset(r[17] or ()),
        link_markers=tuple(r[18] or ()),
    )


# ---------------------------------------------------------------- filters


@dataclass(frozen=True, slots=True)
class Range:
    low: int | None = None
    high: int | None = None

    @classmethod
    def parse(cls, value: str) -> Range:
        """「5」「5-8」「7-」「-4」."""
        m = re.fullmatch(r"\s*(\d+)?\s*(-)?\s*(\d+)?\s*", value)
        if not m or not (m.group(1) or m.group(3)):
            raise ValueError(f"範囲は 5、5-8、7-、-4 のように書きます: {value!r}")
        low = int(m.group(1)) if m.group(1) else None
        high = int(m.group(3)) if m.group(3) else None
        if not m.group(2):
            high = low
        return cls(low, high)

    def contains(self, value: int | None) -> bool:
        if value is None:
            return False
        return (self.low is None or value >= self.low) and (self.high is None or value <= self.high)


def _norm(value: str, suffix: str) -> str:
    return value if value.endswith(suffix) else value + suffix


@dataclass
class CardFilter:
    """All given conditions must hold (and); list values within one condition are or."""

    texts: list[str] = field(default_factory=list)  # each regex must match the text
    not_texts: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)  # each regex must match the name
    not_names: list[str] = field(default_factory=list)
    any_patterns: list[str] = field(default_factory=list)  # name or text or pendulum text
    card_types: list[str] = field(default_factory=list)
    spell_trap_types: list[str] = field(default_factory=list)
    attributes: list[str] = field(default_factory=list)
    races: list[str] = field(default_factory=list)
    monster_types: list[str] = field(default_factory=list)  # all must be present
    not_monster_types: list[str] = field(default_factory=list)
    level: Range | None = None
    rank: Range | None = None
    link: Range | None = None
    atk: Range | None = None
    def_: Range | None = None
    scale: Range | None = None
    extra_deck: bool | None = None  # True: EX deck monsters, False: main deck cards
    timing_miss: bool = False  # only cards with an effect that can miss its timing

    def __post_init__(self) -> None:
        self.card_types = [CARD_TYPES.get(t, t) for t in self.card_types]
        self.attributes = [_norm(a, "属性") for a in self.attributes]
        self.races = [_norm(r, "族") for r in self.races]
        self._rx = {
            "texts": [re.compile(p) for p in self.texts],
            "not_texts": [re.compile(p) for p in self.not_texts],
            "names": [re.compile(p) for p in self.names],
            "not_names": [re.compile(p) for p in self.not_names],
            "any": [re.compile(p) for p in self.any_patterns],
        }

    def matches(self, card: Card) -> bool:
        body = card.full_text()
        if any(not rx.search(body) for rx in self._rx["texts"]):
            return False
        if any(rx.search(body) for rx in self._rx["not_texts"]):
            return False
        if any(
            not (rx.search(card.name) or rx.search(card.ruby or "")) for rx in self._rx["names"]
        ):
            return False
        if any(rx.search(card.name) or rx.search(card.ruby or "") for rx in self._rx["not_names"]):
            return False
        whole = f"{card.name}\n{body}"
        if any(not rx.search(whole) for rx in self._rx["any"]):
            return False
        if self.card_types and card.card_type not in self.card_types:
            return False
        if self.spell_trap_types and card.spell_trap_type not in self.spell_trap_types:
            return False
        if self.attributes and card.attribute not in self.attributes:
            return False
        if self.races and card.race not in self.races:
            return False
        if any(t not in card.monster_types for t in self.monster_types):
            return False
        if any(t in card.monster_types for t in self.not_monster_types):
            return False
        for rng, value in (
            (self.level, card.level),
            (self.rank, card.rank),
            (self.link, card.link),
            (self.atk, card.atk),
            (self.def_, card.def_),
            (self.scale, card.pendulum_scale),
        ):
            if rng is not None and not rng.contains(value):
                return False
        if self.extra_deck is not None:
            if card.card_type != "モンスター" and self.extra_deck:
                return False
            if card.card_type == "モンスター" and card.extra_deck != self.extra_deck:
                return False
        return not (self.timing_miss and not any(e.timing_miss for e in split_effects(card.text)))

    def matched_lines(self, card: Card) -> list[str]:
        """The lines of the text that the text / any patterns hit (all lines if none given)."""
        rxs = self._rx["texts"] + self._rx["any"]
        lines = card.full_text().splitlines()
        if not rxs:
            return lines
        return [line for line in lines if any(rx.search(line) for rx in rxs)]


# ---------------------------------------------------------------- effects

_NUMBERED = re.compile(r"(?=[①②③④⑤⑥⑦⑧⑨⑩][：:])")


@dataclass(frozen=True, slots=True)
class EffectText:
    label: str  # 「①」..., or "" for the text before the numbered effects
    text: str
    timing_miss: bool  # an optional 「〜時に発動できる」 trigger effect


def _misses_timing(text: str) -> bool:
    """An optional trigger effect activated 「〜時に」 can miss its timing.

    Quick effects never miss timing: those responding to an activation (「〜が発動した時」, such
    as hand traps) and those that say they can be activated on the opponent's turn.
    Mandatory triggers (「発動する」) and 「〜場合」 triggers do not miss timing either.
    """
    head = text.split("。", 1)[0]
    if not re.search(r"時(?:に|、[^。]*?)発動できる", head):
        return False
    if "発動した時" in head or "相手ターンでも発動できる" in text:
        return False
    # A trigger at a moment of the game (「バトルフェイズ開始時」「エンドフェイズ時」
    # 「ダメージ計算時」) is not caused by another process, so it does not miss its timing.
    if re.search(r"(?:開始時|終了時|フェイズ時|計算時|計算前|計算後)", head):
        return False
    return "自分・相手" not in head and "相手メインフェイズ" not in head


def split_effects(text: str) -> list[EffectText]:
    """Split a card text at ①②... ; each part is checked for timing."""
    parts = [p for p in _NUMBERED.split(text) if p.strip()]
    out = []
    for part in parts:
        label = part[0] if part[0] in "①②③④⑤⑥⑦⑧⑨⑩" else ""
        out.append(EffectText(label, part.strip(), _misses_timing(part) if label else False))
    return out


# ---------------------------------------------------------------- rule names

_RULE_NAME = re.compile(
    r"このカード(?:のカード名|名)?はルール上((?:「[^」]+」(?:カード)?、?)+)(として|としても)扱う"
)


@dataclass(frozen=True, slots=True)
class RuleName:
    """The names a card is treated as under the rules (「このカード名はルール上「X」…扱う」)."""

    names: tuple[str, ...]
    also: bool  # 「としても扱う」: also an X card; 「として扱う」: its name is X

    def mark(self) -> str:
        quoted = "".join(f"「{n}」" for n in self.names)
        return f"ルール上{quoted}カードとしても扱う" if self.also else f"ルール上{quoted}として扱う"


def rule_names(card: Card) -> RuleName | None:
    """Read the rule name sentence from the text or the pendulum text (None if absent).

    Display only: the name filters do not use it.
    """
    m = _RULE_NAME.search(card.full_text())
    if not m:
        return None
    return RuleName(tuple(re.findall(r"「([^」]+)」", m.group(1))), m.group(2) == "としても")


# ---------------------------------------------------------------- search


def search(cards: Iterable[Card], flt: CardFilter) -> list[Card]:
    return [c for c in cards if flt.matches(c)]


def normalize_name(name: str) -> str:
    """Fold width (NFKC), drop spaces and unify hyphens, so a name typed with a space matches.

    The long vowel mark (ー) is kept: it is part of katakana words.
    """
    folded = unicodedata.normalize("NFKC", name)
    folded = re.sub(r"[\s\u3000]", "", folded)
    return re.sub(r"[\u2010-\u2015\u2212]", "-", folded)


def find_by_name(cards: Sequence[Card], name: str) -> tuple[Card | None, list[str]]:
    """The card with this name, or None with up to 10 names containing it.

    Names are compared after normalize_name, and the reading (ruby) also counts.
    """
    for c in cards:
        if c.name == name:
            return c, []
    key = normalize_name(name)
    same = [c for c in cards if normalize_name(c.name) == key]
    if len(same) == 1:
        return same[0], []
    close = [
        c.name
        for c in cards
        if key in normalize_name(c.name) or (c.ruby and key in normalize_name(c.ruby))
    ]
    return None, close[:10]


# ---------------------------------------------------------------- commands


def _effect_marks(card: Card) -> str:
    labels = [e.label for e in split_effects(card.text) if e.timing_miss]
    return f" [タイミングを逃し得る: {''.join(labels)}]" if labels else ""


def _rule_name_mark(card: Card) -> str:
    rn = rule_names(card)
    return f" [{rn.mark()}]" if rn else ""


def _adoption_mark(card: Card, adoption: Mapping[int, Adoption] | None) -> str:
    """No mark when no deck was collected (None); 「採用例なし」 for a card in no collected deck."""
    if adoption is None:
        return ""
    a = adoption.get(card.cid)
    if a is None:
        return " [採用例なし]"
    return f" [採用例: {a.summary()} ({a.category_summary()})]"


def _print_card(
    card: Card,
    *,
    lines: Sequence[str] | None = None,
    adoption: Mapping[int, Adoption] | None = None,
) -> None:
    mark = _adoption_mark(card, adoption)
    print(f"- {card.name} ({card.summary()}){_effect_marks(card)}{_rule_name_mark(card)}{mark}")
    for line in card.full_text().splitlines() if lines is None else lines:
        print(f"    {line}")


def filter_from_args(args: argparse.Namespace) -> CardFilter:
    def ranges(name: str) -> Range | None:
        value = getattr(args, name, None)
        return Range.parse(value) if value else None

    extra = getattr(args, "extra_deck", False)
    main = getattr(args, "main_deck", False)
    return CardFilter(
        texts=list(getattr(args, "text", []) or []),
        not_texts=list(getattr(args, "not_text", []) or []),
        names=list(getattr(args, "name", []) or []),
        not_names=list(getattr(args, "not_name", []) or []),
        any_patterns=[p for p in [getattr(args, "pattern", None)] if p],
        card_types=list(getattr(args, "type", []) or []),
        spell_trap_types=list(getattr(args, "spell_trap_type", []) or []),
        attributes=list(getattr(args, "attribute", []) or []),
        races=list(getattr(args, "race", []) or []),
        monster_types=list(getattr(args, "monster_type", []) or []),
        not_monster_types=list(getattr(args, "not_monster_type", []) or []),
        level=ranges("level"),
        rank=ranges("rank"),
        link=ranges("link"),
        atk=ranges("atk"),
        def_=ranges("defense"),
        scale=ranges("scale"),
        extra_deck=True if extra else False if main else None,
        timing_miss=bool(getattr(args, "timing_miss", False)),
    )


def run_search(
    args: argparse.Namespace, cards: Sequence[Card], adoption: Mapping[int, Adoption] | None = None
) -> int:
    flt = filter_from_args(args)
    hits = search(cards, flt)
    adopted: Mapping[int, Adoption] = adoption or {}
    if getattr(args, "adopted", False):
        hits = [c for c in hits if c.cid in adopted]
    if getattr(args, "not_adopted", False):
        hits = [c for c in hits if c.cid not in adopted]
    for pattern in getattr(args, "adopted_in", []) or []:
        rx = re.compile(pattern)
        hits = [
            c
            for c in hits
            if c.cid in adopted and any(rx.search(k) for k, _ in adopted[c.cid].by_category)
        ]
    limit = int(getattr(args, "limit", 30))
    print(f"{len(hits)} 件 (新しい順に {min(len(hits), limit)} 件を表示)")
    for card in hits[:limit]:
        lines = None if getattr(args, "full", False) else flt.matched_lines(card)
        _print_card(card, lines=lines, adoption=adoption)
    return 0


def run_show(
    args: argparse.Namespace, cards: Sequence[Card], adoption: Mapping[int, Adoption] | None = None
) -> int:
    status = 0
    for name in getattr(args, "names", []):
        card, close = find_by_name(cards, name)
        if card is None:
            hint = f" (候補: {'、'.join(close)})" if close else ""
            print(f"見つかりません: {name}{hint}")
            status = 2
            continue
        reading = f" (読み: {card.ruby})" if card.ruby else ""
        print(f"## {card.name}{reading} (cid {card.cid})")
        print(card.summary() + _adoption_mark(card, adoption))
        rn = rule_names(card)
        if rn:
            print(f"ルール上の名前: {rn.mark().removeprefix('ルール上')}")
        for e in split_effects(card.text):
            mark = "  [任意の「時」の誘発効果: タイミングを逃し得る]" if e.timing_miss else ""
            print(e.text + mark)
        if card.pendulum_text:
            print(f"[P] {card.pendulum_text}")
        print()
    return status


def run_deck(
    args: argparse.Namespace, cards: Sequence[Card], adoption: Mapping[int, Adoption] | None = None
) -> int:
    from ocg_card_db.decks import load_deck

    deck = load_deck(Path(args.path))
    by_cid = {c.cid: c for c in cards}
    print(f"## {deck.name}")
    for title, part in (("メイン", deck.main), ("EX", deck.extra), ("サイド", deck.side)):
        if not part:
            continue
        print(f"{title} ({sum(c.count for c in part)} 枚)")
        for entry in part:
            card = by_cid.get(entry.cid)
            info = (
                f" ({card.summary()}){_rule_name_mark(card)}{_adoption_mark(card, adoption)}"
                if card
                else " (ローカルDBにない)"
            )
            print(f"- {entry.name} ×{entry.count}{info}")
    return 0


def load_trends(conn: psycopg.Connection[tuple[object, ...]]) -> list[tuple[int, str, list[int]]]:
    """The latest ranking: (rank, label, main card cids)."""
    exists = conn.execute("SELECT to_regclass('deck_trends') IS NOT NULL").fetchone()
    if not exists or not exists[0]:
        return []
    rows = conn.execute(
        "SELECT rank, label, card_cids FROM deck_trends"
        " WHERE fetched_on = (SELECT max(fetched_on) FROM deck_trends) ORDER BY rank"
    ).fetchall()
    return [(int(r[0]), str(r[1]), list(r[2])) for r in rows]  # type: ignore[call-overload]


def run_trends(trends: Sequence[tuple[int, str, list[int]]], cards: Sequence[Card]) -> int:
    if not trends:
        print("ランキングが取り込まれていません (ocg-card-db decks fetch)")
        return 2
    names = {c.cid: c.name for c in cards}
    print("人気デッキランキング (公式イベントに登録されたデッキから算出。取り込んだ時点のもの)")
    for rank, label, cids in trends:
        print(f"{rank:>2}. {label}: {'、'.join(names.get(c, str(c)) for c in cids)}")
    return 0


def run_cooccur(
    args: argparse.Namespace,
    cards: Sequence[Card],
    deck_cards: Mapping[DeckRef, DeckCards],
    hidden: Set[int] = frozenset(),
) -> int:
    name = str(args.name)
    card, close = find_by_name(cards, name)
    if card is None:
        hint = f" (候補: {'、'.join(close)})" if close else ""
        print(f"見つかりません: {name}{hint}")
        return 2
    if not deck_cards:
        print("公開デッキが取り込まれていません (ocg-card-db decks fetch)")
        return 2
    co = cooccurrence(deck_cards, card.cid, getattr(args, "section", None), hidden)
    names = {c.cid: c.name for c in cards}
    note = "取り込んだ公開デッキでの集計。採用率ではない"
    print(f"{card.name} を含む公開デッキ: {co.decks} 件 ({note})")
    for row in co.rows[: int(getattr(args, "limit", 30))]:
        cats = "、".join(f"{k} {n}" for k, n in row.by_category)
        print(f"- {names.get(row.cid, str(row.cid))} {row.decks}/{co.decks} ({cats})")
    return 0
