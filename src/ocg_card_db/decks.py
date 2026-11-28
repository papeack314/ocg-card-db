"""Deck recipes from the official database's deck detail page (member_deck.action, saved HTML).

Only card ids, names and counts are kept: they are used as context and as the baseline of the
synergy evaluation (docs/strategy/synergy-agent.md 3.3). Card texts are not read.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SECTIONS = {
    "monster": "main",
    "spell": "main",
    "trap": "main",
    "extra": "extra",
    "side": "side",
}

_TABLE = re.compile(
    r'<table id="(monster|spell|trap|extra|side)_list" class="deck_list">(.*?)</table>', re.S
)
_ROW = re.compile(r"<tr class='[^']*row'[^>]*>(.*?)</tr>", re.S)
_NAME = re.compile(r'<td class="card_name">\s*<div class="icon">\s*<span>(.*?)</span>', re.S)
_CID = re.compile(r"cid=(\d+)")
_NUM = re.compile(r'<td class="num">\s*<span>(\d+)</span>', re.S)
_TITLE = re.compile(r'<meta name="description" content="([^"/]*)')


class DeckParseError(Exception):
    """The page has no deck list."""


@dataclass(frozen=True, slots=True)
class DeckCard:
    cid: int
    name: str
    count: int


@dataclass
class Deck:
    name: str
    main: list[DeckCard] = field(default_factory=list)
    extra: list[DeckCard] = field(default_factory=list)
    side: list[DeckCard] = field(default_factory=list)

    def all_cards(self) -> list[DeckCard]:
        return [*self.main, *self.extra, *self.side]

    def to_yaml(self) -> str:
        def part(cards: list[DeckCard]) -> list[dict[str, object]]:
            return [{"name": c.name, "cid": c.cid, "count": c.count} for c in cards]

        data = {"name": self.name, "main": part(self.main), "extra": part(self.extra)}
        if self.side:
            data["side"] = part(self.side)
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def parse_deck_html(page: str) -> Deck:
    title = _TITLE.search(page)
    deck = Deck(html.unescape(title.group(1)).strip() if title else "")
    found = False
    for kind, body in _TABLE.findall(page):
        found = True
        target = getattr(deck, SECTIONS[kind])
        for row in _ROW.findall(body):
            name, cid, num = _NAME.search(row), _CID.search(row), _NUM.search(row)
            if not (name and cid and num):
                continue
            target.append(
                DeckCard(int(cid.group(1)), html.unescape(name.group(1)).strip(), int(num.group(1)))
            )
    if not found:
        raise DeckParseError("デッキの一覧 (monster_list など) が見つかりません")
    return deck


def load_deck(path: Path) -> Deck:
    """A deck from saved HTML or from the YAML written by ``Deck.to_yaml``."""
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        data = yaml.safe_load(text)

        def part(key: str) -> list[DeckCard]:
            return [
                DeckCard(int(c["cid"]), str(c["name"]), int(c["count"])) for c in data.get(key, [])
            ]

        return Deck(str(data.get("name", path.stem)), part("main"), part("extra"), part("side"))
    return parse_deck_html(text)
