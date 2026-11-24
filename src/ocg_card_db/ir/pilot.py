"""Pilot set definition (pilot/pilot_set.yaml) and its resolution to cards (research R12)."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ocg_card_db.ir.repository import CardRecord


class PilotSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    themes: list[str] = Field(default_factory=list)
    cards: list[str] = Field(default_factory=list)
    generic_cards: list[str] = Field(default_factory=list)


class PilotError(Exception):
    """The pilot definition cannot be read."""


def load_pilot(path: Path) -> PilotSet:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return PilotSet.model_validate(data)
    except OSError as exc:
        raise PilotError(f"パイロット集合の定義を読めません: {path}: {exc}") from exc
    except (yaml.YAMLError, ValueError) as exc:
        raise PilotError(f"パイロット集合の定義の形式が正しくありません: {path}: {exc}") from exc


@dataclass(frozen=True, slots=True)
class Resolution:
    cids: tuple[int, ...]
    by_theme: dict[str, tuple[int, ...]] = field(default_factory=dict)
    unresolved: tuple[str, ...] = ()


def _theme_pattern(theme: str) -> re.Pattern[str]:
    return re.compile("「[^」]*" + re.escape(theme))


def theme_members(theme: str, cards: Iterable[CardRecord]) -> tuple[int, ...]:
    """Cards whose name contains the theme or whose text mentions it inside 「」."""
    pattern = _theme_pattern(theme)
    return tuple(
        c.cid
        for c in cards
        if theme in c.name or pattern.search(c.text) or pattern.search(c.pendulum_text or "")
    )


def resolve_names(
    names: Sequence[str], cards: Iterable[CardRecord]
) -> tuple[dict[str, int], list[str]]:
    by_name = {c.name: c.cid for c in cards}
    found = {n: by_name[n] for n in names if n in by_name}
    missing = [n for n in names if n not in by_name]
    return found, missing


def resolve(pilot: PilotSet, cards: Sequence[CardRecord]) -> Resolution:
    cids: set[int] = set()
    by_theme: dict[str, tuple[int, ...]] = {}
    unresolved: list[str] = []
    for theme in pilot.themes:
        members = theme_members(theme, cards)
        by_theme[theme] = members
        if not members:
            unresolved.append(f"テーマ: {theme}")
        cids.update(members)
    found, missing = resolve_names([*pilot.cards, *pilot.generic_cards], cards)
    cids.update(found.values())
    unresolved.extend(f"カード: {name}" for name in missing)
    return Resolution(tuple(sorted(cids)), by_theme, tuple(unresolved))
