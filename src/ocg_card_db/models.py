"""Domain models produced by the parser and consumed by the repository."""

import dataclasses
import hashlib
import json
from dataclasses import dataclass
from typing import Literal

CardType = Literal["モンスター", "魔法", "罠"]
StopReason = Literal["completed", "reached_existing", "page_limit", "error", "interrupted"]


@dataclass(frozen=True, slots=True)
class ParsedMonster:
    """Monster-specific attributes of a card, using master *names* rather than IDs."""

    attribute: str
    species: str
    monster_types: tuple[str, ...]
    level: int | None
    rank: int | None
    link: int | None
    link_markers: tuple[str, ...]
    atk: int | None
    atk_raw: str | None
    def_: int | None
    def_raw: str | None
    pendulum_scale: int | None
    pendulum_text: str | None


@dataclass(frozen=True, slots=True)
class ParsedCard:
    """One card row from the official search result list."""

    cid: int
    name: str
    ruby: str | None
    card_type: CardType
    text: str | None
    spell_trap_effect: str | None
    monster: ParsedMonster | None


@dataclass(frozen=True, slots=True)
class ParsedPage:
    """One search result page."""

    cards: tuple[ParsedCard, ...]
    total_count: int | None


@dataclass(slots=True)
class SyncResult:
    """Aggregated outcome of one fetch run."""

    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped_duplicates: int = 0
    pages_fetched: int = 0
    stop_reason: StopReason = "completed"
    error: str | None = None


def content_hash(card: ParsedCard) -> str:
    """Return the SHA-256 hex digest of the card's canonical JSON form."""
    payload = json.dumps(
        dataclasses.asdict(card), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
